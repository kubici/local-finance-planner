"""Read current list fields from the same database snapshot as the engine."""
import copy
import json
from fractions import Fraction as F
from pathlib import Path
from runtime import core

ROOT=Path(__file__).resolve().parent

def list_data(db, records):
    parent=ROOT.parent
    meta=dict(db.execute('SELECT key,value FROM metadata'))
    if meta.get('data_origin') == 'portable-v1':
        legacy_fixed = {'positions': []}
        legacy_large = {'positions': [], 'source_sheet': ''}
    else:
        legacy_fixed=json.loads((parent/'fixed-listing.json').read_text())
        legacy_large=json.loads((parent/'large-listing.json').read_text())
        if any(x['source_sha256']!=meta['source_sha256'] for x in [legacy_fixed,legacy_large]):
            raise ValueError('LIST_ARCHIVE_SOURCE_MISMATCH')
    old_fixed={p['id']:p for p in legacy_fixed['positions']}
    old_large={p['id']:p for p in legacy_large['positions']}
    fixed=[]
    for p in db.execute("SELECT * FROM positions WHERE role='recurring' ORDER BY id"):
        ss=[dict(s) for s in db.execute('SELECT * FROM states WHERE position_id=? ORDER BY valid_from,component',(p['id'],))]
        points=sorted({s['valid_from'] for s in ss}|{s['valid_to'] for s in ss if s['valid_to']})
        intervals=[]
        for i,m in enumerate(points):
            cs=[];refs=[]
            for s in ss:
                if s['valid_from']<=m and (s['valid_to'] is None or m<s['valid_to']):
                    amount=F(s['amount'])*(-1 if s['kind']=='income' else 1)
                    monthly=amount/(12 if s['basis']=='annual' else 1)
                    allocation=s['allocation'];person_a=allocation in ['person_a','equal','income_ratio'];person_b=allocation in ['person_b','equal','income_ratio']
                    previous=next((c for state in old_fixed.get(p['id'],{}).get('states',[]) if state['from']<=m and (not state['to'] or m<state['to']) for c in state['components'] if c['account']==s['account'] and c['person_a']==person_a and c['person_b']==person_b),{})
                    cs.append({'amount':core.display(amount),'monthly':core.display(monthly),'exact_monthly':str(monthly),
                      'billing':'Jährlich' if s['basis']=='annual' else 'Monatlich','account':s['account'] or 'Nicht zugeordnet',
                      'person_a':person_a,'person_b':person_b,'allocation':{'equal':'50/50','person_a':'Person A','person_b':'Person B','income_ratio':'Nach Einkommen','unassigned':'Noch offen'}[allocation],
                      'shared':previous.get('shared'), 'kind':s['kind']})
                    refs.extend(json.loads(s['source_refs']))
            intervals.append({'from':m,'to':points[i+1] if i+1<len(points) else None,'components':cs,
              'monthly':core.display(sum((F(c['exact_monthly']) for c in cs),F(0))),'refs':sorted(set(refs))})
        if not intervals: raise ValueError('FIXED_POSITION_WITHOUT_STATES')
        fixed.append({**dict(p),'enabled':bool(p['enabled']),'states':intervals,'source':copy.deepcopy(old_fixed.get(p['id'],{}).get('source',[]))})
    large=[]
    for r in records:
        signed=F(r['amount'])*(-1 if r['kind']=='expense' else 1)
        allocation=r['allocation']
        share={'equal':(signed/2,signed/2),'person_a':(signed,F(0)),'person_b':(F(0),signed),'unassigned':(F(0),F(0))}[allocation]
        original=copy.deepcopy(old_large.get(r['id']))
        large.append({**r,'due':r['month'],'amount_eur':core.display(signed),'exact_amount':str(signed),
          'person_a':allocation in ['equal','person_a'],'person_b':allocation in ['equal','person_b'],
          'shares':{'person_a':str(share[0]),'person_b':str(share[1])},'certainty':original['certainty'] if original else 'plan_value',
          'source_row':original['source_row'] if original else None,'original':original,
          'source_amount':original['source_amount'] if original else None,'source_loads':original['source_loads'] if original else None,
          'migration':{'planning_mode':r['planning_mode'],'simulation_group':r['scenario']} if r['planning_mode']!='included' else None})
    common={'revision':int(meta.get('data_revision','2')),'source_sha256':meta['source_sha256']}
    return {'fixed':{**common,'positions':fixed},'large':{**common,'source_sheet':legacy_large['source_sheet'],'positions':large}}

def compact(plans):
    base=plans['Basis'];metrics=['income','expense','savings','variable','remaining','fixed','large','asset_release']
    variants={}
    for key,plan in plans.items():
        variants[key]={scope:[[[r['amounts_exact'][k] for k in metrics],r['bar'],r['soll'],r['deviation'],
          [entry for entry in r['entries'] if entry[0] not in {e[0] for e in base['scopes'][scope]['rows'][i]['entries']}],r.get('cumulative_change')]
          for i,r in enumerate(value['rows'])] for scope,value in plan['scopes'].items()}
    metadata={k:v for p in plans.values() for k,v in p['positions'].items()}
    transfer_variants={}
    for key,plan in plans.items():
        rows=[[r['month'],[r['accounts'][a['id']]['display'] for a in base['transfers']['accounts']]] for r in plan['transfers']['rows']]
        transfer_variants[key]='Basis' if key!='Basis' and rows==transfer_variants['Basis'] else rows
    return {'base':base,'variant_positions':metadata,'metric_keys':metrics,'variants':variants,
            'transfers':{'accounts':base['transfers']['accounts'],'variants':transfer_variants}}
