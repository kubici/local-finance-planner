"""Local, JSON-driven recurring and one-off planning actions. Python standard library only."""
import argparse
import csv
from datetime import date, datetime, timezone
from decimal import Decimal
from fractions import Fraction
import hashlib
import itertools
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import uuid
from runtime import calculate

ROOT = Path(__file__).resolve().parent
FIELDS = {'name','category','project','planning_mode','scenario','enabled','amount','kind','allocation','account','month'}
REQUIRED = {'name','category','planning_mode','enabled','amount','kind','allocation'}
DDL = '''
CREATE TABLE action_log(request_id TEXT PRIMARY KEY,request_hash TEXT NOT NULL,
 revision INTEGER UNIQUE NOT NULL,created_at TEXT NOT NULL,reason TEXT NOT NULL,
 before_json TEXT,after_json TEXT NOT NULL,result_json TEXT NOT NULL);
CREATE TABLE one_off_details(position_id TEXT PRIMARY KEY REFERENCES positions(id),
 amount TEXT NOT NULL,kind TEXT NOT NULL,allocation TEXT NOT NULL,
 account TEXT REFERENCES accounts(id),month TEXT);
CREATE TRIGGER archive_no_update BEFORE UPDATE ON source_archive
 BEGIN SELECT RAISE(ABORT,'immutable source archive'); END;
CREATE TRIGGER archive_no_delete BEFORE DELETE ON source_archive
 BEGIN SELECT RAISE(ABORT,'immutable source archive'); END;
CREATE TRIGGER archive_no_insert BEFORE INSERT ON source_archive
 BEGIN SELECT RAISE(ABORT,'immutable source archive'); END;
'''

class ActionError(ValueError):
    pass

def connect(path, readonly=False):
    db=sqlite3.connect(Path(path).resolve().as_uri()+('?mode=ro' if readonly else '?mode=rw'),uri=True)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db

def initialize(source, target):
    target=Path(target)
    if target.exists(): raise ActionError('TARGET_EXISTS: the working copy already exists')
    # Exclusive creation: no accidental overwrite, including concurrent initializations.
    with target.open('xb'): pass
    try:
        with connect(source,True) as src, sqlite3.connect(target) as dst:
            src.backup(dst)
            dst.executescript(DDL)
            dst.execute("INSERT OR REPLACE INTO metadata VALUES('workspace','agent-actions-v1')")
            dst.execute("INSERT OR REPLACE INTO metadata VALUES('data_revision','2')")
            from legacy_profile import seed_confirmed
            seed_confirmed(dst)
            dst.commit()
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return {'workspace':str(target.resolve()),'revision':2}

def meta(db): return dict(db.execute('SELECT key,value FROM metadata'))

def require_workspace(db):
    if meta(db).get('workspace')!='agent-actions-v1':
        raise ActionError('READ_ONLY_CANDIDATE: initialize a writable working copy first')

def catalog(db):
    from monthly_actions import owners
    metadata = meta(db)
    return {'revision':int(metadata.get('data_revision','2')),
      'actions':{
        'budget.set_period':{'required':['budget_id','valid_from','valid_to','amount','unit'],
          'conditional':{'additional_budget':['allocation','account','included']},'optional':['project'],
          'unit':['household_total','per_person']},
        'budget.reset_period':{'required':['budget_id','valid_from','valid_to']},
        'large.create':{'required':sorted(REQUIRED),'optional':sorted(FIELDS-REQUIRED)},
        'large.update':{'required':['position_id','changes'],'changes':sorted(FIELDS)},
        'large.set_included':{'required':['position_id','enabled']},
        'fixed.create':{'required':['name','category','planning_mode','enabled','amount','basis','kind','allocation','valid_from'],'optional':['project','scenario','account','valid_to'],'kind':['expense','income','savings'],'allocation':['equal','person_a','person_b','income_ratio','unassigned']},
        'fixed.change':{'required':['position_id','component','effective_from','changes'],'changes':['amount','basis','kind','allocation','account'],'note':'An empty changes object reactivates an ended component and preserves later states.'},
        'fixed.end':{'required':['position_id','component','effective_from'],'optional':['cancel_future'],'note':'Cancelling a scheduled later state requires an explicit decision.'},
        'fixed.update':{'required':['position_id','changes'],'changes':['name','category','project','planning_mode','scenario','enabled'],'note':'Item details and inclusion apply to the entire item, including past periods.'},
        'savings.set_period':{'required':['owner','valid_from','valid_to','method'],'conditional':{'fixed':['amount'],'income_percentage':['income_percentage','rounding_increment']},'optional_for_income_percentage':['cap','liquidity'],'note':'A dated rule replaces overlapping periods. The end is exclusive and null means open-ended. A previous rule can resume after a bounded override.'},
        'income.set':{'required':['owner','month','amount'],'note':'Applies to exactly one month.'},
        'income.set_period':{'required':['owner','valid_from','valid_to','amount'],'note':'Specify a period with an exclusive, non-null valid_to. Existing monthly values in the period are replaced.'},
        'bar.set_ist':{'required':['scope','month','amount'],'note':'Zero is a valid observation and the balance can be negative.'},
        'bar.clear_ist':{'required':['scope','month'],'note':'Remove the observation and resume the projection.'},
        'close.apply':{'required':['report_sha256','changes'],
          'note':'Apply explicitly approved actions in one revision. See docs/CLOSING.md.'},
        'month.record':{'required':['month'],'optional':['income','ist'],'note':'Provide at least one non-empty mapping. Values for one month are saved atomically.'}},
      'envelope_required':['request_id','action','expected_revision','reason','values'],
      'enums':{'planning_mode':['included','simulation','parked'],
        'kind':['expense','income','asset_release'],
        'allocation':['equal','person_a','person_b','unassigned'],
        'category':sorted(set(json.loads(metadata.get('categories','[]'))) | {r[0] for r in db.execute('SELECT DISTINCT category FROM positions')}),
        'account':[r[0] for r in db.execute('SELECT id FROM accounts ORDER BY id')],
        'scenario':[r[0] for r in db.execute('SELECT id FROM scenarios ORDER BY id')]},
      'conditional_required':'Included or simulated items require a month and an allocation. Simulation also requires a scenario.',
      'fixed_basis':['monthly','annual'],
      'income_owners':owners(db),
      'bar_scopes':[r[0] for r in db.execute('SELECT scope FROM openings ORDER BY scope')],
      'fixed_interval':'valid_to is exclusive and null means open-ended. Changes apply until the next existing state. Ending applies to the named component.',
      'amount_format':'Non-negative EUR decimal string with up to two fractional digits. The kind determines the sign.',
      'month_format':'YYYY-MM-01. Each entry applies to one month.',
      'budget_periods':json.loads(db.execute("SELECT value FROM rules WHERE id='confirmed'").fetchone()[0]).get('variable_budget_periods',[]),
      'horizon':{k:meta(db)[k] for k in ['horizon_start','horizon_until']}}

def record(db,pid):
    p=db.execute('SELECT * FROM positions WHERE id=?',(pid,)).fetchone()
    if p is None or p['role']!='one_off': raise ActionError('UNKNOWN_LARGE_POSITION')
    result=dict(p);result['enabled']=bool(result['enabled']);result.pop('role')
    detail=db.execute('SELECT * FROM one_off_details WHERE position_id=?',(pid,)).fetchone()
    states=db.execute('SELECT * FROM states WHERE position_id=?',(pid,)).fetchall()
    if detail:
        result.update({k:detail[k] for k in ['amount','kind','allocation','account','month']})
    elif len(states)==1:
        s=states[0];result.update({k:s[k] for k in ['amount','kind','allocation','account']});result['month']=s['valid_from']
    elif not states:
        # Match the original archived sheet name for databases created before localization.
        archives=[json.loads(r[0]) for r in db.execute("SELECT payload FROM source_archive WHERE sheet='Ausgaben - Große Ausgaben'")]
        a=next((x for x in archives if x['id']==pid),None)
        if not a: raise ActionError('MISSING_LARGE_DETAILS')
        amt=Fraction(a['source_amount']); alloc=a['source_allocation']
        result.update(amount=format(Decimal(amt.numerator)/Decimal(amt.denominator),'.2f'),
          kind='expense' if amt<0 else 'income',allocation='equal' if alloc['person_a'] and alloc['person_b'] else 'person_a' if alloc['person_a'] else 'person_b' if alloc['person_b'] else 'unassigned',account=None,month=a['source_due'])
        result['amount']=result['amount'].lstrip('-')
    else: raise ActionError('MULTI_COMPONENT_REVIEW_REQUIRED')
    return result

def validate(db,r):
    if set(r)-FIELDS-{'id'}: raise ActionError('UNKNOWN_FIELDS')
    if REQUIRED-set(r): raise ActionError('MISSING_FIELDS: '+','.join(sorted(REQUIRED-set(r))))
    for k in ['name','category']:
        if not isinstance(r[k],str) or not r[k].strip(): raise ActionError('INVALID_'+k.upper())
    if type(r['enabled']) is not bool: raise ActionError('INVALID_ENABLED')
    for k in ['project','scenario','account']:
        if r.get(k) is not None and (not isinstance(r[k],str) or not r[k].strip()): raise ActionError('INVALID_'+k.upper())
    enums=catalog(db)['enums']
    for k in ['planning_mode','kind','allocation','category','account','scenario']:
        if r.get(k) is not None and r[k] not in enums[k]: raise ActionError('INVALID_'+k.upper())
    if not isinstance(r['amount'],str) or not re.fullmatch(r'(0|[1-9][0-9]*)(\.[0-9]{1,2})?',r['amount']): raise ActionError('INVALID_AMOUNT')
    r['amount']=format(Decimal(r['amount']),'.2f')
    m=r.get('month')
    if m is not None:
        try:
            d=date.fromisoformat(m)
            if d.day!=1 or d.isoformat()!=m or d.year==9999: raise ValueError()
        except (ValueError,TypeError): raise ActionError('INVALID_MONTH')
    if r['planning_mode']=='simulation' and not r.get('scenario'): raise ActionError('SCENARIO_REQUIRED')
    if r['planning_mode']!='simulation' and r.get('scenario'): raise ActionError('SCENARIO_ONLY_FOR_SIMULATION')
    if r['planning_mode']!='parked':
        if not m or r['allocation']=='unassigned': raise ActionError('MONTH_AND_ALLOCATION_REQUIRED')
    # Historical imported records remain editable within their original month; changed/new dates must be in the calculation horizon.

def next_month(m):
    d=date.fromisoformat(m)
    return date(d.year+int(d.month==12),d.month%12+1,1).isoformat()

def plans(path, balance_derivations=None, *, allow_incomplete=False):
    with connect(path, True) as db:
        metadata = meta(db)
        portable = metadata.get('data_origin') == 'portable-v1'
    if portable:
        try:
            return {'Basis': calculate(path, until=metadata['horizon_until'],
                                       balance_derivations=balance_derivations)}
        except ValueError as exc:
            if allow_incomplete and str(exc).startswith('MISSING_FUTURE_INCOME:'):
                return {}
            raise
    from legacy_profile import SCENARIOS
    return {'|'.join(s) or 'Basis':calculate(path,s,balance_derivations=balance_derivations) for n in range(4) for s in itertools.combinations(SCENARIOS,n)}

def changes(before,after):
    out=[]
    for scenario,plan in after.items():
        for scope,value in plan['scopes'].items():
            for a,b in zip(before[scenario]['scopes'][scope]['rows'],value['rows']):
                delta={k:str(Fraction(b['amounts_exact'][k])-Fraction(a['amounts_exact'][k])) for k in b['amounts_exact'] if b['amounts_exact'][k]!=a['amounts_exact'][k]}
                if delta or a['bar']!=b['bar'] or a['soll']!=b['soll'] or a['ist']!=b['ist'] or a['deviation']!=b['deviation']:
                    out.append({'scenario':scenario,'scope':scope,'month':b['month'],'delta_exact':delta,
                      'bar_before':a['bar'],'bar_after':b['bar'],'soll_before':a['soll'],'soll_after':b['soll'],
                      'ist_before':a['ist'],'ist_after':b['ist'],'ist':b['ist'],
                      'deviation_before':a['deviation'],'deviation_after':b['deviation']})
    return out

def mutate_action(db, action, v):
    old = None
    if action.startswith('fixed.'):
        from fixed_actions import mutate
        old,new=mutate(db,action,v,catalog(db)['enums'],ActionError)
    elif action.startswith('budget.'):
        from budget_rules import mutate
        old,new=mutate(db,action,v,ActionError)
    elif action.startswith('savings.'):
        from savings_rules import mutate
        old,new=mutate(db,action,v,ActionError)
    elif action.startswith(('income.','bar.','month.')):
        from monthly_actions import mutate
        old,new=mutate(db,action,v,ActionError)
    else:
        if action=='large.create':
            if set(v)-FIELDS: raise ActionError('UNKNOWN_FIELDS')
            new={**v,'id':'large-'+uuid.uuid4().hex}
            for k in ['project','scenario','account','month']: new.setdefault(k,None)
        elif action in ['large.update','large.set_included']:
            allowed={'position_id','changes'} if action=='large.update' else {'position_id','enabled'}
            if set(v)!=allowed or not isinstance(v['position_id'],str): raise ActionError('INVALID_ACTION_VALUES')
            old=record(db,v['position_id']);new=dict(old)
            if action=='large.update':
                if not isinstance(v['changes'],dict) or not v['changes'] or set(v['changes'])-FIELDS: raise ActionError('INVALID_CHANGES')
                new.update(v['changes'])
            else: new['enabled']=v['enabled']
        else: raise ActionError('UNKNOWN_ACTION')
        validate(db,new)
        if new['month'] and (old is None or new['month']!=old['month']):
            m=meta(db)
            if not m['horizon_start']<=new['month']<m['horizon_until']: raise ActionError('OUTSIDE_VALIDATED_HORIZON')
        if old==new: raise ActionError('NO_CHANGE')
        pvalues=[new[k] for k in ['name','category','project','planning_mode','scenario','enabled']]
        if old is None:
            db.execute("INSERT INTO positions VALUES(?,?,?,?, 'one_off',?,?,?)",[new['id'],*pvalues[:3],*pvalues[3:]])
        else:
            db.execute('UPDATE positions SET name=?,category=?,project=?,planning_mode=?,scenario=?,enabled=? WHERE id=?',pvalues+[new['id']])
        refs=[]
        existing=db.execute('SELECT source_refs FROM states WHERE position_id=?',(new['id'],)).fetchall()
        for r in existing: refs.extend(json.loads(r[0]))
        db.execute('DELETE FROM states WHERE position_id=?',(new['id'],))
        db.execute('INSERT OR REPLACE INTO one_off_details VALUES(?,?,?,?,?,?)',[new['id']]+[new[k] for k in ['amount','kind','allocation','account','month']])
        if new['month']:
            db.execute("INSERT INTO states(position_id,component,valid_from,valid_to,amount,basis,kind,allocation,account,source_refs) VALUES(?,'oneoff',?,?,?,'monthly',?,?,?,?)",[new['id'],new['month'],next_month(new['month']),new['amount'],new['kind'],new['allocation'],new['account'],json.dumps(sorted(set(refs)))])
    return old, new


def execute(path,request,preview=False):
    if preview:
        with tempfile.TemporaryDirectory() as td:
            copy=Path(td)/'preview.sqlite'
            with connect(path,True) as src,sqlite3.connect(copy) as dst: src.backup(dst)
            result=execute(copy,request)
            return {**result,'preview':True,'committed':False}
    if not isinstance(request,dict) or set(request)!={'request_id','action','expected_revision','reason','values'}: raise ActionError('INVALID_REQUEST_ENVELOPE')
    for k in ['request_id','reason','action']:
        if not isinstance(request[k],str) or not request[k].strip(): raise ActionError('INVALID_'+k.upper())
    if type(request['expected_revision']) is not int or not isinstance(request['values'],dict): raise ActionError('INVALID_REQUEST_TYPES')
    fingerprint=hashlib.sha256(json.dumps(request,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    with connect(path) as db:
        require_workspace(db)
        db.execute('BEGIN IMMEDIATE')
        prior=db.execute('SELECT * FROM action_log WHERE request_id=?',(request['request_id'],)).fetchone()
        if prior:
            if prior['request_hash']!=fingerprint: raise ActionError('REQUEST_ID_CONFLICT')
            return {**json.loads(prior['result_json']),'replayed':True}
        rev=int(meta(db)['data_revision'])
        if rev!=request['expected_revision']: raise ActionError('REVISION_CONFLICT: current revision '+str(rev))
        before_plans=plans(path, allow_incomplete=True)
        action = request['action']
        values = request['values']
        if action == 'close.apply':
            from closing import mutate_batch
            old, new = mutate_batch(db, values, mutate_action, ActionError)
        else:
            old, new = mutate_action(db, action, values)
        db.execute("UPDATE metadata SET value=? WHERE key='data_revision'",(str(rev+1),))
        if db.execute('PRAGMA foreign_key_check').fetchall(): raise ActionError('FOREIGN_KEY_VIOLATION')
        with tempfile.TemporaryDirectory() as td:
            staged=Path(td)/'staged.sqlite';staged.write_bytes(db.serialize())
            after_plans=plans(staged, allow_incomplete=True)
        result={'preview':False,'committed':True,'request_id':request['request_id'],'revision':rev+1,
          'before':old,'after':new,'impacts':changes(before_plans,after_plans) if before_plans else [],
          'issues':[{ 'scenario':s,'scope':scope,'month':row['month'],'issues':row['issues']} for s,p in after_plans.items() for scope,value in p['scopes'].items() for row in value['rows'] if row['issues']]}
        if meta(db).get('data_origin') == 'portable-v1':
            result['plan_status'] = 'ready' if after_plans else 'missing_income'
        adjustments = {scenario: plan['savings_adjustments'] for scenario, plan in after_plans.items() if 'savings_adjustments' in plan}
        if adjustments:
            result['savings_adjustments'] = adjustments
        db.execute('INSERT INTO action_log VALUES(?,?,?,?,?,?,?,?)',(request['request_id'],fingerprint,rev+1,datetime.now(timezone.utc).isoformat(),request['reason'],json.dumps(old,ensure_ascii=False),json.dumps(new,ensure_ascii=False),json.dumps(result,ensure_ascii=False)))
        db.commit()
        return result

def export(path,target,balance_derivations=None):
    # One consistent read snapshot for all scenario variants and record exports.
    target=Path(target)
    if target.exists(): raise ActionError('TARGET_EXISTS: use a new snapshot directory')
    with tempfile.TemporaryDirectory() as td:
        snap=Path(td)/'snapshot.sqlite'
        with connect(path,True) as src,sqlite3.connect(snap) as dst: src.backup(dst)
        data=plans(snap,balance_derivations)
        with connect(snap,True) as db:
            records=[record(db,r[0]) for r in db.execute("SELECT id FROM positions WHERE role='one_off' ORDER BY id")]
            revision=int(meta(db).get('data_revision','2'))
            from view_data import list_data
            listings=list_data(db,records)
        target.mkdir(parents=True)
        (target/'plans.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
        (target/'large-expenses.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
        (target/'listings.json').write_text(json.dumps(listings,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
        with (target/'monthly.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['revision','scenario','scope','month','income','fixed','large','savings','variable','remaining','bar','soll','ist'])
            for s,p in data.items():
                for scope,value in p['scopes'].items():
                    for r in value['rows']: w.writerow([revision,s,scope,r['month']]+[r['amounts'][k] for k in ['income','fixed','large','savings','variable','remaining']]+[r['bar'],r['soll'],r['ist']])
        files=['plans.json','large-expenses.json','listings.json','monthly.csv']
        (target/'snapshot.json').write_text(json.dumps({'revision':revision,'files':files,'source_sha256':data['Basis']['source_sha256'],
          'sha256':{name:hashlib.sha256((target/name).read_bytes()).hexdigest() for name in files}},indent=2),encoding='utf-8')
    return {'revision':revision,'output':str(target.resolve()),'scenarios':len(data)}

if __name__=='__main__':
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('init');p.add_argument('--source',type=Path,default=ROOT/'candidate.sqlite');p.add_argument('--db',type=Path,required=True)
    for command in ['describe','show','show-month','apply','export']:
        p=sub.add_parser(command);p.add_argument('--db',type=Path,required=True)
        if command=='show': p.add_argument('--position-id',required=True)
        if command=='show-month': p.add_argument('--month',required=True)
        if command=='apply': p.add_argument('--request',type=Path,required=True);p.add_argument('--preview',action='store_true')
        if command=='export': p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    try:
        if args.command=='init': result=initialize(args.source,args.db)
        elif args.command=='apply': result=execute(args.db,json.loads(args.request.read_text(encoding='utf-8')),args.preview)
        elif args.command=='export': result=export(args.db,args.output)
        else:
            with connect(args.db,True) as db:
                if args.command=='describe': result=catalog(db)
                elif args.command=='show-month':
                    from monthly_actions import inspect
                    result=inspect(db,args.month,ActionError)
                else:
                    p=db.execute('SELECT role FROM positions WHERE id=?',(args.position_id,)).fetchone()
                    if p and p['role']=='recurring':
                        from fixed_actions import read
                        result=read(db,args.position_id,ActionError)
                    else: result=record(db,args.position_id)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ActionError,ValueError,sqlite3.Error) as e:
        print(json.dumps({'error':str(e)},ensure_ascii=False));raise SystemExit(2)
