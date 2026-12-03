"""Dated recurring-position changes. Caller owns transaction, validation and audit."""
from datetime import date
from decimal import Decimal
import json
import re
import uuid

POSITION_FIELDS={'name','category','project','planning_mode','scenario','enabled'}
STATE_FIELDS={'amount','basis','kind','allocation','account'}
CREATE_REQUIRED={'name','category','planning_mode','enabled','amount','basis','kind','allocation','valid_from'}
CREATE_OPTIONAL={'project','scenario','account','valid_to'}


def read(db,pid,E):
    p=db.execute('SELECT * FROM positions WHERE id=?',(pid,)).fetchone()
    if p is None or p['role']!='recurring':raise E('UNKNOWN_FIXED_POSITION')
    result=dict(p);result['enabled']=bool(result['enabled'])
    result['states']=[dict(s) for s in db.execute('SELECT * FROM states WHERE position_id=? ORDER BY component,valid_from',(pid,))]
    for s in result['states']:s['source_refs']=json.loads(s['source_refs'])
    return result


def valid_month(m,E):
    try:
        d=date.fromisoformat(m)
        if d.day!=1 or d.isoformat()!=m or d.year==9999:raise ValueError()
    except (ValueError,TypeError):raise E('INVALID_MONTH')


def validate_position(db,p,enums,E):
    for field in ['name','category']:
        if not isinstance(p.get(field),str) or not p[field].strip():raise E('INVALID_'+field.upper())
    if type(p.get('enabled')) is not bool:raise E('INVALID_ENABLED')
    if p.get('category') not in enums['category']:raise E('INVALID_CATEGORY')
    if p.get('planning_mode') not in enums['planning_mode']:raise E('INVALID_PLANNING_MODE')
    for field in ['project','scenario']:
        if p.get(field) is not None and (not isinstance(p[field],str) or not p[field].strip()):raise E('INVALID_'+field.upper())
    if p.get('scenario') is not None and p['scenario'] not in enums['scenario']:raise E('INVALID_SCENARIO')
    if p['planning_mode']=='simulation' and not p.get('scenario'):raise E('SCENARIO_REQUIRED')
    if p['planning_mode']!='simulation' and p.get('scenario'):raise E('SCENARIO_ONLY_FOR_SIMULATION')


def validate_state(s,p,enums,E):
    if not isinstance(s.get('amount'),str) or not re.fullmatch(r'(0|[1-9][0-9]*)(\.[0-9]{1,2})?',s['amount']):raise E('INVALID_AMOUNT')
    s['amount']=format(Decimal(s['amount']),'.2f')
    if s.get('basis') not in ['monthly','annual']:raise E('INVALID_BASIS')
    if s.get('kind') not in ['expense','income','savings']:raise E('INVALID_FIXED_KIND')
    if s.get('allocation') not in ['equal','person_a','person_b','income_ratio','unassigned']:raise E('INVALID_ALLOCATION')
    if p['planning_mode']!='parked' and s['allocation']=='unassigned':raise E('ALLOCATION_REQUIRED')
    if s.get('account') is not None and s['account'] not in enums['account']:raise E('INVALID_ACCOUNT')
    valid_month(s['valid_from'],E)
    if s.get('valid_to') is not None:
        valid_month(s['valid_to'],E)
        if s['valid_to']<=s['valid_from']:raise E('INVALID_INTERVAL')


def check_horizon(db,m,E):
    meta=dict(db.execute('SELECT key,value FROM metadata'))
    if not meta['horizon_start']<=m<meta['horizon_until']:raise E('OUTSIDE_VALIDATED_HORIZON')


def put_state(db,pid,s):
    db.execute('INSERT INTO states(position_id,component,valid_from,valid_to,amount,basis,kind,allocation,account,source_refs) VALUES(?,?,?,?,?,?,?,?,?,?)',
        [pid]+[s[k] for k in ['component','valid_from','valid_to','amount','basis','kind','allocation','account']]+[json.dumps(s['source_refs'])])


def mutate(db,action,v,enums,E):
    if action=='fixed.create':
        if set(v)-CREATE_REQUIRED-CREATE_OPTIONAL or CREATE_REQUIRED-set(v):raise E('INVALID_FIXED_CREATE_FIELDS')
        p={k:v.get(k) for k in POSITION_FIELDS};p.update(id='fixed-'+uuid.uuid4().hex,role='recurring')
        s={k:v.get(k) for k in STATE_FIELDS|{'valid_from','valid_to'}};s.update(component='main',source_refs=[])
        validate_position(db,p,enums,E);validate_state(s,p,enums,E);check_horizon(db,s['valid_from'],E)
        db.execute('INSERT INTO positions VALUES(?,?,?,?,?,?,?,?)',[p[k] for k in ['id','name','category','project','role','planning_mode','scenario','enabled']])
        put_state(db,p['id'],s)
        return None,read(db,p['id'],E)
    if action not in ['fixed.change','fixed.end','fixed.update']:raise E('UNKNOWN_ACTION')
    if not isinstance(v.get('position_id'),str):raise E('POSITION_ID_REQUIRED')
    old=read(db,v['position_id'],E);pid=old['id']
    if action=='fixed.update':
        if set(v)!={'position_id','changes'} or not isinstance(v['changes'],dict) or not v['changes'] or set(v['changes'])-POSITION_FIELDS:raise E('INVALID_CHANGES')
        p={**old,**v['changes']};validate_position(db,p,enums,E)
        if p==old:raise E('NO_CHANGE')
        # Moving a parked record into the plan requires complete allocation on every state.
        for s in p['states']:validate_state(dict(s),p,enums,E)
        db.execute('UPDATE positions SET name=?,category=?,project=?,planning_mode=?,scenario=?,enabled=? WHERE id=?',[p[k] for k in ['name','category','project','planning_mode','scenario','enabled']]+[pid])
        return old,read(db,pid,E)
    allowed={'position_id','component','effective_from','changes'} if action=='fixed.change' else {'position_id','component','effective_from','cancel_future'}
    required=allowed if action=='fixed.change' else allowed-{'cancel_future'}
    if set(v)-allowed or required-set(v):raise E('INVALID_ACTION_VALUES')
    m=v['effective_from'];valid_month(m,E);check_horizon(db,m,E)
    if not isinstance(v['component'],str):raise E('COMPONENT_REQUIRED')
    states=[s for s in old['states'] if s['component']==v['component']]
    if not states:raise E('UNKNOWN_COMPONENT')
    active=next((s for s in states if s['valid_from']<=m and (not s['valid_to'] or m<s['valid_to'])),None)
    if action=='fixed.end':
        if type(v.get('cancel_future',False)) is not bool:raise E('INVALID_CANCEL_FUTURE')
        future=[s for s in states if s['valid_from']>=m]
        if future and not v.get('cancel_future',False):raise E('PLANNED_CHANGES_NEED_DECISION')
        if not active and not future:raise E('NO_CHANGE')
        for s in future:db.execute('DELETE FROM states WHERE id=?',(s['id'],))
        if active and active['valid_from']<m:
            db.execute('UPDATE states SET valid_to=? WHERE id=?',(m,active['id']))
        result=read(db,pid,E)
        if not result['states']:raise E('EMPTY_POSITION_USE_EXCLUSION: vor Beginn die Position ausschließen statt beenden')
        return old,result
    c=v['changes']
    if not isinstance(c,dict) or set(c)-STATE_FIELDS:raise E('INVALID_CHANGES')
    previous=active or next((s for s in reversed(states) if s['valid_from']<m),None)
    if not previous:raise E('NO_PRIOR_STATE: für diese Komponente ist kein früherer Zustand vorhanden')
    new={**previous,**c,'valid_from':m}
    if active:
        new['valid_to']=active['valid_to']
    else:
        new['valid_to']=next((s['valid_from'] for s in states if s['valid_from']>m),None)
    validate_state(new,old,enums,E)
    if active and all(new[k]==active[k] for k in STATE_FIELDS):raise E('NO_CHANGE')
    if active and active['valid_from']==m:
        db.execute('UPDATE states SET amount=?,basis=?,kind=?,allocation=?,account=? WHERE id=?',[new[k] for k in ['amount','basis','kind','allocation','account']]+[active['id']])
    else:
        if active:db.execute('UPDATE states SET valid_to=? WHERE id=?',(m,active['id']))
        put_state(db,pid,new)
    return old,read(db,pid,E)
