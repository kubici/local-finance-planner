"""Headless monthly calculation from the candidate's relational database."""
from pathlib import Path
from fractions import Fraction as F
import importlib.util
import sqlite3
import sys
import json
import argparse
import hashlib

ROOT = Path(__file__).resolve().parent
for name in ['candidate_core', 'candidate_balance']:
    spec = importlib.util.spec_from_file_location(name, ROOT / ('core.py' if name.endswith('core') else 'balance.py'))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
core, balance = sys.modules['candidate_core'], sys.modules['candidate_balance']

def add_source_positions(db, selected, add, module_positions=None):
    for p in db.execute('SELECT * FROM positions ORDER BY id'):
        if not p['enabled'] or p['planning_mode'] == 'parked' or (p['scenario'] and p['scenario'] not in selected and p['id'] not in (module_positions or {})):
            continue
        by_component = {}
        for s in db.execute('SELECT * FROM states WHERE position_id=? ORDER BY component,valid_from', (p['id'],)):
            if s['allocation'] == 'unassigned':
                continue
            pid = p['id'] + '/' + s['component']
            by_component.setdefault((pid,s['kind'],s['account']), []).append(core.State(s['id'],pid,s['valid_from'],s['valid_to'],s['amount'],s['basis'],s['allocation'],s['account'] or '',True,'plan',False,frozenset()))
        for (pid,kind,account), states in by_component.items():
            # Account/kind may change within one canonical dated component.
            # Separate trace IDs keep historic details attached to the correct account.
            if sum(key[0]==pid for key in by_component)>1:
                suffix=hashlib.sha256(json.dumps([kind,account]).encode()).hexdigest()[:12]
                trace_id=pid+'/'+suffix
                states=[core.State(s.id,trace_id,s.from_month,s.to_month,s.amount,s.amount_basis,s.allocation,s.account_id,s.included,s.certainty,s.ratio_role,s.explicit_fields) for s in states]
            else:
                trace_id=pid
            add(trace_id,p['name'],kind,states,account,p['role'],p['project'],p['category'])

def calculate(db_path, scenarios=(), until=None, module_ids=None, _base_for_longterm=False, balance_derivations=None):
    db = sqlite3.connect(f'file:{Path(db_path).resolve()}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    db.execute('BEGIN')  # One consistent read snapshot for catalog and financial rows.
    meta = dict(db.execute('SELECT key,value FROM metadata'))
    portable = meta.get('data_origin') == 'portable-v1'
    if until is None:
        until = meta['horizon_until']
        if not portable:
            from legacy_profile import HORIZON_UNTIL
            until = HORIZON_UNTIL
    start = meta['horizon_start']
    if until>meta['horizon_until']:
        raise ValueError('MISSING_REFERENCE_HORIZON: this candidate is limited to the validated import horizon')
    months = core.months(start, until)
    income = {(r['owner'], r['month']): F(r['amount']) for r in db.execute("SELECT * FROM monthly_inputs WHERE role='income'")}
    variable = {r['month']: F(r['amount']) for r in db.execute("SELECT * FROM monthly_inputs WHERE role='variable'")}
    savings = {(r['owner'], r['month']): F(r['amount']) for r in db.execute("SELECT * FROM monthly_inputs WHERE role='savings'")}
    if any((person, m) not in income for m in months for person in ['person_a','person_b']):
        db.close()
        raise ValueError('MISSING_FUTURE_INCOME: horizon exceeds available income inputs')
    if portable:
        for key in income:
            savings.setdefault(key, F(0))
        for month in months:
            variable.setdefault(month, F(0))
    rules = json.loads(db.execute("SELECT value FROM rules WHERE id='confirmed'").fetchone()[0])
    from budget_rules import resolve as resolve_budgets
    from savings_rules import apply as apply_savings, constrain_liquidity, liquidity_targets
    variable, additional_budgets = resolve_budgets(
        rules, months, variable, not portable and 'without-variable-dynamics' in scenarios
    )
    savings = apply_savings(rules['confirmed_savings_periods'], months, income, savings)
    targets = liquidity_targets(rules['confirmed_savings_periods'], months)
    selection = None
    if module_ids is not None:
        try:
            if scenarios:raise ValueError('MIXED_SCENARIO_SELECTION')
            import modules
            selection = modules.resolve(db, module_ids)
            if not _base_for_longterm and any(r['module_id'] in selection['selected_modules'] for r in modules.catalog(db).get('domains',[])):raise ValueError('DOMAIN_PROFILES_REQUIRE_LONGTERM')
            if not _base_for_longterm and modules.active_periods(db,selection['selected_modules'],meta['current_month'],until):
                raise ValueError('MODULE_ASSUMPTIONS_REQUIRE_LONGTERM')
        except Exception:
            db.close()
            raise
    selected = set(scenarios) - {'without-variable-dynamics'}
    if not selected <= {r[0] for r in db.execute('SELECT id FROM scenarios')}:
        raise ValueError('UNKNOWN_SCENARIO')
    positions, metadata = [], {}
    def add(pid, name, kind, states, account=None, role='recurring', project=None, category=None):
        positions.append(core.Position(pid, name, kind, 1, tuple(states), {}))
        metadata[pid] = {'name':name, 'group':{'income':'Einkommen','expense':'Große Ausgabe' if role=='one_off' else 'Fixkosten','savings':'Sparplan','variable':'Variabel','asset_release':'Vermögensumschichtung'}[kind],
            'account':account or 'Nicht zugeordnet', 'role':role, 'project':project, 'category':category}
    add_source_positions(db, selected, add, None if selection is None else selection['position_sources'])
    def series(pid,name,kind,owner,values,ratio=False,account=None,role='input',project=None):
        states = []
        for i,m in enumerate(months):
            if m not in values:
                continue
            amount = core.display(values[m])
            # Zero income must remain included so the ratio fallback can be explicit.
            states.append(core.State(100000+len(positions)*1000+i,pid,m,months[i+1] if i+1<len(months) else until,amount,'monthly',owner,account or '',True,'plan',ratio,frozenset()))
        add(pid,name,kind,states,account,role,project)
    def input_series(contributions):
        for person in ('person_a', 'person_b'):
            series('income-'+person, 'Einkommen '+person, 'income', person, {m: income[person,m] for m in months}, True)
            series('etf-'+person, 'ETF-Sparplan '+person, 'savings', person, {m: contributions[person,m] for m in months})
        series('variable', 'Variables Haushaltsbudget', 'variable', 'equal', variable)
        for (budget_id, allocation, account, project), values in additional_budgets.items():
            # A trace keeps its allocation/target metadata across all dated states.
            fingerprint = hashlib.sha256(json.dumps([allocation, account, project]).encode()).hexdigest()[:12]
            series(f'budget/{budget_id}/{fingerprint}', budget_id, 'variable', allocation, values,
                   account=account, role='budget', project=project)

    revision = int(meta.get('data_revision', '2'))
    base_count = len(positions)
    input_series(savings)
    result = core.calculate(positions,start,until,revision)
    diagnostics = {}
    if targets:
        openings = dict(db.execute('SELECT scope,amount FROM openings'))
        observations = {(r['scope'], r['month']): r['amount'] for r in db.execute('SELECT * FROM observations')}
        adjusted, diagnostics = constrain_liquidity(savings, targets, result['months'], openings, observations)
        if diagnostics:
            del positions[base_count:]
            input_series(adjusted)
            result = core.calculate(positions,start,until,revision)
    from transfers import project as transfer_project
    account_order = 'id'
    if not portable:
        from legacy_profile import TRANSFER_ORDER
        account_order = TRANSFER_ORDER
    target_accounts = [dict(a) for a in db.execute(
        "SELECT id,name,account_type FROM accounts WHERE account_type IN ('space','joint_bank_account') ORDER BY " + account_order
    )]
    joint_targets=[a['id'] for a in target_accounts if a['account_type']=='joint_bank_account']
    transfer_rows=[{'month':r['month'],'accounts':transfer_project(r['trace'],{k:v['role'] for k,v in metadata.items()},[a['id'] for a in target_accounts],joint_targets[0] if len(joint_targets)==1 else None)} for r in result['months']]
    refs = json.loads(db.execute("SELECT value FROM rules WHERE id='original_plan'").fetchone()[0])
    data = {'revision':revision,'current':meta['current_month'],'source_sha256':meta['source_sha256'],'horizon':result['horizon'],'positions':metadata,'scopes':{},'selected_scenarios':sorted(selected),'notes':['Separater Migrationskandidat; kein produktiver Datenstand.','Quellen unverändert; bestätigte Korrekturen angewandt.','Individuelle Einkommen nur innerhalb des vorhandenen Quellhorizonts; keine erfundene Verlängerung.']}
    if portable:
        data['data_origin'] = 'portable-v1'
        data['notes'] = ['Planung auf Basis der Daten dieser Instanz.']
    for scope in ['household','person_a','person_b']:
        opening = db.execute('SELECT amount FROM openings WHERE scope=?',(scope,)).fetchone()
        obs = {r['month']:r['amount'] for r in db.execute('SELECT * FROM observations WHERE scope=?',(scope,))}
        projection = None if opening is None else balance.serialize(balance.project(opening[0],[(m,F(result['months'][i]['totals'][scope]['remaining']['exact'])) for i,m in enumerate(months)],obs))
        rows=[]; cumulative=F(0)
        for i,m in enumerate(months):
            total = result['months'][i]['totals'][scope]
            fixed=F(0);large=F(0);entries=[];asset=F(0)
            for t in result['months'][i]['trace']:
                amount=F(t['effective_monthly']['exact'] if scope=='household' else t['shares'][scope]['exact'])
                if not amount:
                    continue
                entries.append([t['position_id'],core.display(amount)])
                md=metadata[t['position_id']]
                if t['kind']=='expense':
                    if md['role']=='one_off':large+=amount
                    else:fixed+=amount
                if t['kind']=='asset_release':asset+=amount
            amounts={k:v['display_eur'] for k,v in total.items()}; exact={k:v['exact'] for k,v in total.items()}
            amounts.update(fixed=core.display(fixed),large=core.display(large),asset_release=core.display(asset));exact.update(fixed=str(fixed),large=str(large),asset_release=str(asset))
            cumulative += F(total['remaining']['exact'])
            b=projection[i] if projection else None
            original=next((r for r in refs['scopes'].get(scope,{}).get('rows',[]) if r['month']==m),None)
            rows.append({'month':m,'amounts':amounts,'amounts_exact':exact,'cumulative_change':core.display(cumulative),'bar':None if b is None else b['bar']['display_eur'],'soll':None if b is None else b['soll']['display_eur'],'ist':None if b is None or b['ist'] is None else b['ist']['display_eur'],'deviation':None if b is None or b['deviation'] is None else b['deviation']['display_eur'],'ratio':{p:float(F(v)) for p,v in result['months'][i]['ratio'].items()},'entries':entries,'issues':result['months'][i]['issues'],'reference':None if original is None else original['reference'],'previous':None if original is None else {**original['amounts'],'bar':original['bar'],'soll':original['soll'],'ist':original['ist']}})
        data['scopes'][scope]={'rows':rows,'balance_known':opening is not None,'change_since':start}
    data['transfers']={'accounts':target_accounts,'rows':transfer_rows,'variable_target_resolved':len(joint_targets)==1}
    if diagnostics:
        data['savings_adjustments'] = [{'owner': owner, 'month': month, **detail}
                                       for (owner, month), detail in diagnostics.items()]
    if selection is not None:data['module_selection']=selection
    db.close()
    definitions=rules.get('balance_derivations',{}) if balance_derivations is None else balance_derivations
    if not isinstance(definitions,dict):raise ValueError('INVALID_BALANCE_DERIVATIONS')
    if definitions:
        from derived_balances import apply as derive
        data=derive(data,definitions)
    return data

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--db',type=Path,default=ROOT/'candidate.sqlite')
    parser.add_argument('--scenario',action='append',default=[])
    parser.add_argument('--module',action='append',default=None)
    parser.add_argument('--until')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    result=calculate(args.db,args.scenario,args.until,args.module)
    if args.output:args.output.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')))
    else:print(json.dumps(result,ensure_ascii=False,separators=(',',':')))
