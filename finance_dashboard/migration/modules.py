"""Revisioned planning-only project/module catalog; cost records remain authoritative."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3
from pathlib import Path
import planning

DDL = '''
CREATE TABLE lt_projects(id TEXT PRIMARY KEY,name TEXT NOT NULL,archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN(0,1)),legacy_label TEXT UNIQUE);
CREATE TABLE lt_modules(id TEXT PRIMARY KEY,name TEXT NOT NULL,project_id TEXT REFERENCES lt_projects(id),enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN(0,1)),base_revision INTEGER NOT NULL,legacy_scenario TEXT UNIQUE);
CREATE TABLE lt_module_positions(module_id TEXT NOT NULL REFERENCES lt_modules(id),position_id TEXT NOT NULL REFERENCES positions(id),PRIMARY KEY(module_id,position_id));
'''
DYNAMICS_DDL = '''
CREATE TABLE lt_alternative_groups(id TEXT PRIMARY KEY,name TEXT NOT NULL);
CREATE TABLE lt_module_alternatives(module_id TEXT PRIMARY KEY REFERENCES lt_modules(id),group_id TEXT NOT NULL REFERENCES lt_alternative_groups(id));
CREATE TABLE lt_module_periods(id TEXT PRIMARY KEY,parameter_id TEXT NOT NULL REFERENCES lt_parameters(id),owner TEXT NOT NULL,module_id TEXT NOT NULL REFERENCES lt_modules(id),valid_from TEXT NOT NULL,valid_to TEXT,value_json TEXT NOT NULL,certainty TEXT NOT NULL,origin TEXT NOT NULL,source TEXT NOT NULL,as_of TEXT NOT NULL,version INTEGER NOT NULL,CHECK(valid_to IS NULL OR valid_to>valid_from));
CREATE INDEX lt_module_period_lookup ON lt_module_periods(module_id,parameter_id,owner,valid_from);
'''

SELECTION_DDL = '''
CREATE TABLE lt_selections(id TEXT PRIMARY KEY,name TEXT NOT NULL,scenario_id TEXT REFERENCES lt_scenarios(id),base_revision INTEGER NOT NULL,archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN(0,1)),version INTEGER NOT NULL);
CREATE TABLE lt_selection_modules(selection_id TEXT NOT NULL REFERENCES lt_selections(id),module_id TEXT NOT NULL REFERENCES lt_modules(id),PRIMARY KEY(selection_id,module_id));
'''

DOMAIN_DDL = 'CREATE TABLE lt_module_domains(module_id TEXT PRIMARY KEY REFERENCES lt_modules(id),kind TEXT NOT NULL,config_json TEXT NOT NULL,source TEXT NOT NULL,as_of TEXT NOT NULL,version INTEGER NOT NULL);'

ACTIONS = {
 'module.configure_domain': {'required':['id','kind','config','source','as_of']},
 'module.clear_domain': {'required':['id']},
 'selection.create': {'required':['id','name','module_ids'],'optional':['scenario_id']},
 'selection.update': {'required':['id','changes'],'changes':['name','module_ids','scenario_id','archived']},
 'selection.rebase': {'required':['id','base_revision']},
 'project.create': {'required':['id','name']},
 'project.update': {'required':['id','changes'],'changes':['name','archived']},
 'module.create': {'required':['id','name'],'optional':['project_id']},
 'module.update': {'required':['id','changes'],'changes':['name','project_id','enabled']},
 'module.rebase': {'required':['id','base_revision']},
 'module.attach': {'required':['id','position_id']},
 'module.detach': {'required':['id','position_id']},
 'alternative.create': {'required':['id','name']},
 'alternative.update': {'required':['id','name']},
 'module.set_alternative': {'required':['id','group_id']},
 'module.set_period': {'required':['id','parameter_id','owner','valid_from','valid_to','value','certainty','origin','source','as_of']},
 'module.reset_period': {'required':['id','parameter_id','owner','valid_from','valid_to']},
}

def installed(db):
 planning.installed(db)
 row=db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()
 if row is None or row[0] not in ('1','2','3','4'):raise planning.PlanningError('MODULE_MIGRATION_REQUIRED')

def legacy_id(kind,value):
 return kind+'-'+hashlib.sha256(value.encode()).hexdigest()[:24]

def migrate(path):
 # Explicit local-copy migration. Legacy labels/links are imported from the DB,
 # never inferred from examples or made into new cost records.
 planning.migrate(path)
 with closing(planning.connect(path,False)) as db, db:
  db.execute('BEGIN IMMEDIATE')
  if db.execute("SELECT 1 FROM lt_meta WHERE key='modules_schema_version'").fetchone():
   installed(db)
   changed=upgrade_dynamics(db)
   changed=upgrade_selections(db) or changed
   changed=upgrade_domains(db) or changed
   return {'migrated':changed,**catalog(db)}
  for statement in DDL.split(';'):
   if statement.strip():db.execute(statement)
  for row in db.execute("SELECT DISTINCT project FROM positions WHERE project IS NOT NULL AND trim(project)<>'' ORDER BY project"):
   label=row[0];db.execute('INSERT INTO lt_projects(id,name,legacy_label) VALUES(?,?,?)',(legacy_id('project',label),label,label))
  for row in db.execute('SELECT id,name FROM scenarios ORDER BY id'):
   mid=legacy_id('legacy',row['id'])
   db.execute('INSERT INTO lt_modules(id,name,base_revision,legacy_scenario) VALUES(?,?,?,?)',(mid,row['name'],planning.base_revision(db),row['id']))
   db.execute('INSERT INTO lt_module_positions SELECT ?,id FROM positions WHERE scenario=?',(mid,row['id']))
  db.execute("INSERT INTO lt_meta VALUES('modules_schema_version','1')")
  upgrade_dynamics(db)
  upgrade_selections(db)
  upgrade_domains(db)
  return {'migrated':True,**catalog(db)}

def upgrade_dynamics(db):
 if db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()[0] in ('2','3','4'):return False
 for statement in DYNAMICS_DDL.split(';'):
  if statement.strip():db.execute(statement)
 db.execute("UPDATE lt_meta SET value='2' WHERE key='modules_schema_version'")
 return True

def dynamics_installed(db):
 installed(db)
 if db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()[0] not in ('2','3','4'):raise planning.PlanningError('MODULE_DYNAMICS_MIGRATION_REQUIRED')

def catalog(db):
 installed(db)
 extra={}
 version=int(db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()[0])
 if version>=2:
  extra={'alternatives':[dict(r) for r in db.execute('SELECT * FROM lt_alternative_groups ORDER BY id')],
   'alternative_memberships':[dict(r) for r in db.execute('SELECT * FROM lt_module_alternatives ORDER BY module_id')],
   'periods':[dict(r) for r in db.execute('SELECT * FROM lt_module_periods ORDER BY module_id,parameter_id,owner,valid_from,id')]}
 if version>=3:
  extra['selections']=[{**dict(r),'module_ids':[m[0] for m in db.execute('SELECT module_id FROM lt_selection_modules WHERE selection_id=? ORDER BY module_id',(r['id'],))]} for r in db.execute('SELECT * FROM lt_selections ORDER BY id')]
 if version>=4:extra['domains']=[{**dict(r),'config':json.loads(r['config_json'])} for r in db.execute('SELECT * FROM lt_module_domains ORDER BY module_id')]
 return {**extra,'schema_version':version,'revision':planning.revision(db),'base_revision':planning.base_revision(db),
  'projects':[dict(r) for r in db.execute('SELECT * FROM lt_projects ORDER BY id')],
  'modules':[dict(r) for r in db.execute('SELECT * FROM lt_modules ORDER BY id')],
  'memberships':[dict(r) for r in db.execute('SELECT * FROM lt_module_positions ORDER BY module_id,position_id')]}

def upgrade_domains(db):
 if db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()[0]=='4':return False
 db.execute(DOMAIN_DDL)
 db.execute("UPDATE lt_meta SET value='4' WHERE key='modules_schema_version'")
 return True

def configure_domain(db,action,v,rev):
 if db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()[0]!='4':raise planning.PlanningError('DOMAIN_MIGRATION_REQUIRED')
 module(db,v['id'],action=='module.clear_domain')
 if action=='module.clear_domain':db.execute('DELETE FROM lt_module_domains WHERE module_id=?',(v['id'],));return
 import domain_plan
 domain_plan.validate(v['kind'],v['config'])
 if v['kind']=='family':
  for pid in v['config']['cost_position_ids']:position(db,pid)
 from datetime import date
 try:
  if date.fromisoformat(v['as_of']).isoformat()!=v['as_of']:raise ValueError()
 except (TypeError,ValueError):raise planning.PlanningError('INVALID_AS_OF')
 db.execute('INSERT OR REPLACE INTO lt_module_domains VALUES(?,?,?,?,?,?)',(v['id'],v['kind'],planning.dumps(v['config']),planning.text(v['source']),v['as_of'],rev))


def upgrade_selections(db):
 if db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()[0] in ('3','4'):return False
 for statement in SELECTION_DDL.split(';'):
  if statement.strip():db.execute(statement)
 db.execute("UPDATE lt_meta SET value='3' WHERE key='modules_schema_version'")
 return True

def selections_installed(db):
 installed(db)
 if db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()[0] not in ('3','4'):raise planning.PlanningError('SELECTION_MIGRATION_REQUIRED')

def selection(db,sid,allow_stale=False,allow_archived=False):
 selections_installed(db)
 row=db.execute('SELECT * FROM lt_selections WHERE id=?',(planning.identifier(sid),)).fetchone()
 if row is None:raise planning.PlanningError('UNKNOWN_SELECTION')
 if not allow_stale and row['base_revision']!=planning.base_revision(db):raise planning.PlanningError('STALE_SELECTION')
 if not allow_archived and row['archived']:raise planning.PlanningError('ARCHIVED_SELECTION')
 ids=[r[0] for r in db.execute('SELECT module_id FROM lt_selection_modules WHERE selection_id=? ORDER BY module_id',(sid,))]
 return {**dict(row),'module_ids':ids}

def validate_selection(db,ids,sid):
 result=resolve(db,ids)
 if sid is not None:
  scenario=planning.scenario(db,sid)
  if scenario['base_revision']!=planning.base_revision(db):raise planning.PlanningError('STALE_SCENARIO')
  if not scenario['enabled']:raise planning.PlanningError('DISABLED_SCENARIO')
 return result['selected_modules']

def resolve_selection(db,sid):
 saved=selection(db,sid)
 validate_selection(db,saved['module_ids'],saved['scenario_id'])
 return saved

def mutate_selection(db,action,v,rev):
 selections_installed(db);identity=planning.identifier(v['id'])
 if action=='selection.create':
  if db.execute('SELECT 1 FROM lt_selections WHERE id=?',(identity,)).fetchone():raise planning.PlanningError('SELECTION_EXISTS')
  current={'name':planning.text(v['name']),'module_ids':v['module_ids'],'scenario_id':v.get('scenario_id'),'archived':0,'base_revision':planning.base_revision(db)}
 else:
  current=selection(db,identity,True,True)
  if action=='selection.rebase':
   if type(v['base_revision']) is not int or v['base_revision']!=planning.base_revision(db):raise planning.PlanningError('BASE_REVISION_CONFLICT')
   current['base_revision']=v['base_revision']
  else:
   changes=v['changes']
   if not isinstance(changes,dict) or not changes or set(changes)-set(ACTIONS[action]['changes']):raise planning.PlanningError('INVALID_CHANGES')
   for key,value in changes.items():
    if key=='name':value=planning.text(value)
    if key=='archived':
     if type(value) is not bool:raise planning.PlanningError('BOOLEAN_REQUIRED')
     value=int(value)
    current[key]=value
 # Metadata/archive edits are possible on stale/disabled selections; changing
 # references or rebasing always validates them. Never silently rebase on edit.
 references=action in ('selection.create','selection.rebase') or bool(set(v.get('changes',{})) & {'module_ids','scenario_id'}) or v.get('changes',{}).get('archived') is False
 if references:
  if current['base_revision']!=planning.base_revision(db):raise planning.PlanningError('STALE_SELECTION')
  current['module_ids']=validate_selection(db,current['module_ids'],current['scenario_id'])
 if action=='selection.create':db.execute('INSERT INTO lt_selections VALUES(?,?,?,?,?,?)',(identity,current['name'],current['scenario_id'],current['base_revision'],current['archived'],rev))
 else:db.execute('UPDATE lt_selections SET name=?,scenario_id=?,base_revision=?,archived=?,version=? WHERE id=?',(current['name'],current['scenario_id'],current['base_revision'],current['archived'],rev,identity))
 db.execute('DELETE FROM lt_selection_modules WHERE selection_id=?',(identity,))
 db.executemany('INSERT INTO lt_selection_modules VALUES(?,?)',[(identity,mid) for mid in current['module_ids']])


def describe(path):
 with closing(planning.connect(path)) as db:return {**catalog(db),'actions':ACTIONS,'envelope':['request_id','action','expected_revision','expected_base_revision','reason','values']}

def project(db,pid,active=False):
 row=db.execute('SELECT * FROM lt_projects WHERE id=?',(planning.identifier(pid),)).fetchone()
 if row is None:raise planning.PlanningError('UNKNOWN_PROJECT')
 if active and row['archived']:raise planning.PlanningError('ARCHIVED_PROJECT')
 return dict(row)

def module(db,mid,allow_stale=False):
 row=db.execute('SELECT * FROM lt_modules WHERE id=?',(planning.identifier(mid),)).fetchone()
 if row is None:raise planning.PlanningError('UNKNOWN_MODULE')
 if not allow_stale and row['base_revision']!=planning.base_revision(db):raise planning.PlanningError('STALE_MODULE')
 return dict(row)

def position(db,pid):
 if not isinstance(pid,str) or not pid:raise planning.PlanningError('INVALID_POSITION_ID')
 row=db.execute('SELECT id,role FROM positions WHERE id=?',(pid,)).fetchone()
 if row is None:raise planning.PlanningError('UNKNOWN_POSITION')
 if row['role'] not in ('recurring','one_off'):raise planning.PlanningError('MODULE_REQUIRES_COST_POSITION')
 return row

def mutate(db,action,v,rev):
 installed(db)
 if action not in ACTIONS:raise planning.PlanningError('UNKNOWN_ACTION')
 spec=ACTIONS[action];planning.fields(v,spec['required'],spec.get('optional',()))
 identity=planning.identifier(v['id'])
 if action in ('module.configure_domain','module.clear_domain'):return configure_domain(db,action,v,rev)
 if action.startswith('selection.'):
  return mutate_selection(db,action,v,rev)
 if action.startswith('alternative.') or action in ('module.set_alternative','module.set_period','module.reset_period'):
  dynamics_installed(db)
  if action=='alternative.create':
   if db.execute('SELECT 1 FROM lt_alternative_groups WHERE id=?',(identity,)).fetchone():raise planning.PlanningError('ALTERNATIVE_EXISTS')
   db.execute('INSERT INTO lt_alternative_groups VALUES(?,?)',(identity,planning.text(v['name'])))
  elif action=='alternative.update':
   alternative(db,identity);db.execute('UPDATE lt_alternative_groups SET name=? WHERE id=?',(planning.text(v['name']),identity))
  elif action=='module.set_alternative':
   module(db,identity);gid=v['group_id']
   if gid is not None:alternative(db,gid)
   db.execute('DELETE FROM lt_module_alternatives WHERE module_id=?',(identity,))
   if gid is not None:db.execute('INSERT INTO lt_module_alternatives VALUES(?,?)',(identity,gid))
  else:
   module(db,identity,action=='module.reset_period')
   supported={p[0] for p in planning.DEFAULTS}
   if not isinstance(v['parameter_id'],str) or v['parameter_id'] not in supported:raise planning.PlanningError('UNSUPPORTED_MODULE_PARAMETER')
   household=v['parameter_id'].startswith(('variable.','fixed.','inflation.'))
   if v['owner'] not in (['household'] if household else ['person_a','person_b']):raise planning.PlanningError('INVALID_MODULE_PARAMETER_OWNER')
   new=planning.period_value(db,v) if action=='module.set_period' else None
   planning._replace_period(db,{**v,'module_id':identity},new,rev,'lt_module_periods','module_id')
 elif action=='project.create':
  if db.execute('SELECT 1 FROM lt_projects WHERE id=?',(identity,)).fetchone():raise planning.PlanningError('PROJECT_EXISTS')
  db.execute('INSERT INTO lt_projects(id,name) VALUES(?,?)',(identity,planning.text(v['name'])))
 elif action=='module.create':
  if db.execute('SELECT 1 FROM lt_modules WHERE id=?',(identity,)).fetchone():raise planning.PlanningError('MODULE_EXISTS')
  pid=v.get('project_id')
  if pid is not None:project(db,pid,True)
  db.execute('INSERT INTO lt_modules(id,name,project_id,base_revision) VALUES(?,?,?,?)',(identity,planning.text(v['name']),pid,planning.base_revision(db)))
 elif action.endswith('.update'):
  changes=v['changes']
  if not isinstance(changes,dict) or not changes or set(changes)-set(spec['changes']):raise planning.PlanningError('INVALID_CHANGES')
  is_project=action.startswith('project.')
  current=project(db,identity) if is_project else module(db,identity,True)
  for key,value in changes.items():
   if key=='name':value=planning.text(value)
   elif key in ('enabled','archived'):
    if type(value) is not bool:raise planning.PlanningError('BOOLEAN_REQUIRED')
    value=int(value)
   elif key=='project_id' and value is not None:project(db,value,True)
   current[key]=value
  if is_project:db.execute('UPDATE lt_projects SET name=?,archived=? WHERE id=?',(current['name'],current['archived'],identity))
  else:db.execute('UPDATE lt_modules SET name=?,project_id=?,enabled=? WHERE id=?',(current['name'],current['project_id'],current['enabled'],identity))
 elif action=='module.rebase':
  module(db,identity,True)
  if type(v['base_revision']) is not int or v['base_revision']!=planning.base_revision(db):raise planning.PlanningError('BASE_REVISION_CONFLICT')
  db.execute('UPDATE lt_modules SET base_revision=? WHERE id=?',(v['base_revision'],identity))
 else:
  module(db,identity,action=='module.detach');position(db,v['position_id'])
  if action=='module.attach':db.execute('INSERT OR IGNORE INTO lt_module_positions VALUES(?,?)',(identity,v['position_id']))
  else:db.execute('DELETE FROM lt_module_positions WHERE module_id=? AND position_id=?',(identity,v['position_id']))

def execute(path,request,preview=False):
 if not isinstance(request,dict) or request.get('action') not in ACTIONS:raise planning.PlanningError('UNKNOWN_ACTION')
 return planning.execute(path,request,preview)

def legacy_selection(db,names):
 installed(db)
 ids=[]
 for name in names:
  row=db.execute('SELECT id FROM lt_modules WHERE legacy_scenario=?',(name,)).fetchone()
  if row is None:raise planning.PlanningError('UNKNOWN_LEGACY_SCENARIO')
  ids.append(row[0])
 return sorted(set(ids))

def resolve(db,module_ids):
 installed(db)
 if not isinstance(module_ids,(list,tuple)) or any(not isinstance(x,str) for x in module_ids):raise planning.PlanningError('INVALID_MODULE_SELECTION')
 selected=sorted(set(module_ids));sources={}
 for mid in selected:
  m=module(db,mid)
  if not m['enabled']:raise planning.PlanningError('DISABLED_MODULE')
  for row in db.execute('SELECT position_id FROM lt_module_positions WHERE module_id=? ORDER BY position_id',(mid,)):
   position(db,row[0]);sources.setdefault(row[0],[]).append(mid)
 groups={}
 if db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()[0] in ('2','3','4'):
  for mid in selected:
   row=db.execute('SELECT group_id FROM lt_module_alternatives WHERE module_id=?',(mid,)).fetchone()
   if row:
    if row[0] in groups:raise planning.PlanningError('INCOMPATIBLE_MODULE_ALTERNATIVES: '+row[0])
    groups[row[0]]=mid
 # Ordinary base costs stay in the base, even when attached to a module.
 # Disabled/parked positions stay excluded by the existing runtime rules.
 return {'selected_modules':selected,'position_sources':sources,'revision':planning.revision(db),'base_revision':planning.base_revision(db)}

def alternative(db,gid):
 row=db.execute('SELECT * FROM lt_alternative_groups WHERE id=?',(planning.identifier(gid),)).fetchone()
 if row is None:raise planning.PlanningError('UNKNOWN_ALTERNATIVE_GROUP')
 return dict(row)

def active_periods(db,selected,start,end):
 if db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()[0] not in ('2','3','4'):return []
 return [dict(r) for mid in selected for r in db.execute('SELECT * FROM lt_module_periods WHERE module_id=? AND valid_from<? AND (valid_to IS NULL OR valid_to>?) ORDER BY parameter_id,owner,valid_from,id',(mid,end,start))]

def check_assumptions(db,selected,start,end,scenario_id=None):
 rows=active_periods(db,selected,start,end)
 for i,row in enumerate(rows):
  left=max(start,row['valid_from']);right=min(end,row['valid_to'] or end)
  for other in rows[i+1:]:
   if (row['parameter_id'],row['owner'])==(other['parameter_id'],other['owner']) and max(left,other['valid_from'])<min(right,other['valid_to'] or end):raise planning.PlanningError('COMPETING_MODULE_ASSUMPTIONS: '+row['parameter_id']+'/'+row['owner'])
  if scenario_id is not None:
   s=planning.scenario(db,scenario_id)
   domain=planning.definition(db,row['parameter_id'])['domain']
   if s['enabled'] and json.loads(s['domains_json']).get(domain,True):
    conflict=db.execute('SELECT 1 FROM lt_periods WHERE scenario_id=? AND parameter_id=? AND owner=? AND valid_from<? AND (valid_to IS NULL OR valid_to>?)',(scenario_id,row['parameter_id'],row['owner'],right,left)).fetchone()
    if conflict:raise planning.PlanningError('COMPETING_SCENARIO_MODULE_ASSUMPTIONS: '+row['parameter_id']+'/'+row['owner'])
 return rows

def resolve_period(db,key,owner,at,selected,central=None):
 if db.execute("SELECT value FROM lt_meta WHERE key='modules_schema_version'").fetchone()[0] not in ('2','3','4') or not selected:return central
 ids=sorted(set(selected));marks=','.join('?' for _ in ids)
 rows=[dict(r) for r in db.execute('SELECT * FROM lt_module_periods WHERE module_id IN ('+marks+') AND parameter_id=? AND owner=? AND valid_from<=? AND (valid_to IS NULL OR valid_to>?) ORDER BY module_id,id',(*ids,key,owner,at,at))]
 if len(rows)>1:raise planning.PlanningError('COMPETING_MODULE_ASSUMPTIONS: '+key+'/'+owner)
 if not rows:return central
 if central is not None and central['layer']=='scenario':raise planning.PlanningError('COMPETING_SCENARIO_MODULE_ASSUMPTIONS: '+key+'/'+owner)
 row=rows[0];definition=planning.definition(db,key)
 return {**row,'scenario_id':None,'value':planning.validate_value(definition,json.loads(row['value_json'])),'layer':'module','unit':definition['unit']}

def main():
 p=argparse.ArgumentParser();p.add_argument('command',choices=['migrate','describe','apply']);p.add_argument('--db',type=Path,required=True);p.add_argument('--request',type=Path);p.add_argument('--preview',action='store_true');a=p.parse_args()
 if a.command=='apply' and not a.request:p.error('--request required')
 if a.preview and a.command!='apply':p.error('--preview is only supported for apply')
 try:
  result=migrate(a.db) if a.command=='migrate' else describe(a.db) if a.command=='describe' else execute(a.db,json.loads(a.request.read_text()),a.preview)
  print(planning.dumps(result))
 except (planning.PlanningError,sqlite3.Error,ValueError) as error:
  print(planning.dumps({'error':str(error)}));raise SystemExit(2)
if __name__=='__main__':main()
