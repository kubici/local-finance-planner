"""Reuse accepted UI with separate candidate data and local scenario selection."""
from pathlib import Path
import json
import argparse
import re
import hashlib

ROOT=Path(__file__).resolve().parent
PARENT=ROOT.parent
DEFAULT_OUTPUT=ROOT/'finance-dashboard-review.html'
LEGACY_OUTPUT=ROOT/'Finanzdashboard_Migrationskandidat.html'
load=lambda p:json.loads(p.read_text())
parser=argparse.ArgumentParser()
parser.add_argument('--inline',type=Path)
parser.add_argument('--snapshot',type=Path)
parser.add_argument('--output',type=Path)
parser.add_argument('--history',type=Path)
parser.add_argument('--history-sha256')
parser.add_argument('--current-only',action='store_true')

args=parser.parse_args()
if args.output and args.output.suffix.lower()!='.html':parser.error('--output must be an HTML file')
if args.snapshot:
    if not args.output:parser.error('--snapshot requires --output to protect the validated report')
    if args.output.resolve() in {DEFAULT_OUTPUT.resolve(), LEGACY_OUTPUT.resolve()}:
        parser.error('VALIDATED_REVIEW_PROTECTED: choose a different output path')
    manifest=load(args.snapshot/'snapshot.json')
    for name in ['plans.json','large-expenses.json','listings.json','monthly.csv']:
        if hashlib.sha256((args.snapshot/name).read_bytes()).hexdigest()!=manifest['sha256'][name]:
            raise ValueError('SNAPSHOT_HASH_MISMATCH: '+name)
    plans=load(args.snapshot/'plans.json');listings=load(args.snapshot/'listings.json')
    if any(p['revision']!=manifest['revision'] or p['source_sha256']!=manifest['source_sha256'] for p in [*plans.values(),*listings.values()]):
        raise ValueError('SNAPSHOT_REVISION_MISMATCH')
    from view_data import compact
    bundle=compact(plans)
else:
    bundle=load(ROOT/'scenario-plans.json')
if args.history:
    if not args.snapshot or not args.history_sha256:
        parser.error('--history requires --snapshot and --history-sha256')
    from history import digest, validate
    raw = args.history.read_bytes()
    if digest(raw) != args.history_sha256:
        raise ValueError('HISTORY_REFERENCE_MISMATCH')
    archive = validate(json.loads(raw))
else:
    archive = None
base=bundle.pop('base')
if not args.snapshot:
    from legacy_profile import review_listings
    fixed, large, draft = review_listings(PARENT, load)
else:
    # Workspace exports contain the current listings and any available provenance.
    draft={'position_changes':{},'large_expense_changes':[]}
if args.snapshot:
    fixed=listings['fixed'];large=listings['large']
    draft['position_changes']={p['id']:{'planning_mode':p['planning_mode'],'certainty':'plan_value'} for p in fixed['positions'] if p['planning_mode']!='included'}
for scope in base['scopes']:
    for row in base['scopes'][scope]['rows']:
        if args.current_only:
            row.pop('reference',None)
            row.pop('previous',None)
        else:
            if row['reference'] is not None:row['reference']['asset_release']='0.00'
            if row['previous'] is not None:row['previous']['asset_release']='0.00'
text=(PARENT/'preview-template.html').read_text()
controls=(PARENT/'common-controls.html').read_text()
for token in ['PAST_OPTIONS','FUTURE_OPTIONS']:
    choices=list(range(13))+[18,24,36,60]+([120] if token=='PAST_OPTIONS' else [])
    controls=controls.replace('{{'+token+'}}',''.join(f'<option value="{v}">{v} months</option>' for v in choices))
for token,name in [('FIXED_STATUS_FILTER','fixed-status-filter.html'),('LARGE_STATUS_FILTER','large-status-filter.html')]:controls=controls.replace('{{'+token+'}}',(PARENT/name).read_text())
controls=controls.replace('Candidate engine</option>','Migration candidate</option><option value="previous">Previous engine</option>')
if args.snapshot:
    controls=controls.replace('Migration candidate</option>','Working copy</option>')
    for kind in ['large','fixed']:
        at=controls.index('<fieldset>',controls.index('id="'+kind+'Filter"'))
        end=controls.index('</fieldset>',at)
        controls=controls[:end]+'<label><input type="checkbox" data-status-filter="'+kind+'" data-label="Excluded" value="excluded">Excluded</label>'+controls[end:]
# Folding acts on one list, so place it in that list's own header.
for title,close_id,open_id in [('Details','closeAll','openAll'),('Recurring costs','fixedCloseAll','fixedOpenAll'),('Large expenses','largeCloseAll','largeOpenAll')]:
    pattern=r'<div class="expandtools"><button id="'+close_id+r'".*?</div>'
    match=re.search(pattern,controls,re.S)
    assert match,close_id
    actions=match.group(0).replace('class="expandtools"','class="expandtools" role="group" aria-label="'+title+' expand and collapse"')
    controls=controls[:match.start()]+controls[match.end():]
    header=r'(<div class="panelhead">\s*<div><h2>'+re.escape(title)+r'</h2><p>.*?</p></div>)(\s*</div>)'
    text,count=re.subn(header,lambda m:m.group(1)+actions+m.group(2),text,count=1,flags=re.S)
    assert count==1,title
portable = base.get('data_origin') == 'portable-v1'
names = []
if not portable:
    from legacy_profile import SCENARIOS
    names = (SCENARIOS[0], SCENARIOS[2], SCENARIOS[1])
scenario='<section class="workspacecontrols scenarioModules" aria-label="Scenarios"><strong>Base plan</strong><div class="moduleList">'+''.join('<label class="check"><span><strong>'+name+'</strong><small>Saved scenario</small></span><input type="checkbox" data-scenario="'+name+'" aria-label="'+name+'"/><span class="switchState" aria-hidden="true"></span></label>' for name in names)+'</div><p class="periodcaption" id="scenarioCaption" aria-live="polite">No scenario selected</p></section>'
if portable:
    scenario='<p id="scenarioCaption" hidden></p>'
controls+='<div id="transfersControls" hidden></div>'
if not args.current_only:
    text=text.replace('</header>', '<label class="datasource">Data source<select id="mode"><option value="engine">Current financial plan</option><option value="previous">Previous engine</option><option value="numbers">Numbers reference</option></select></label></header>',1)
text=text.replace('</nav><main>', '<button type="button" data-view="transfers" aria-pressed="false">Transfers</button></nav><main>',1)
transfer_panel=(PARENT/'transfers-view.html').read_text()
text=text.replace('<div class="foot">',transfer_panel+'<div class="foot">',1)
text=text.replace('{{COMMON_CONTROLS}}',controls+'<p id="activeScenarioSummary" class="periodcaption" role="status" hidden></p>')
if portable:
    text=re.sub(r'(<div class="foot">).*?<br>',r'\1Planning data for this instance.<br>',text,count=1,flags=re.S)
text=text.replace('<div class="foot">',scenario+'<div class="foot">',1)
text=text.replace('{{COMMON_CSS}}',(PARENT/'common-controls.css').read_text()).replace('{{STATUS_CSS}}',(PARENT/'status-filters.css').read_text())
text=text.replace('</style>','''
#finance-period-controls .panelhead:has(.expandtools){align-items:flex-start;justify-content:flex-start;flex-wrap:wrap;gap:12px}
#finance-period-controls .panelhead .expandtools{margin-left:0}
@media(max-width:600px){#finance-period-controls .panelhead .expandtools{margin-left:0;width:100%}}
@media(pointer:coarse){#finance-period-controls .panelhead .expandtools button{min-height:44px}}
</style>''',1)
for token,data in [('STATUS_JSON',draft),('FIXED_JSON',fixed),('DASHBOARD_JSON',base),('LARGE_JSON',large)]:
    text=text.replace('{{'+token+'}}',json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c'))
text=text.replace('Prototype 0.6 · read-only','Migration candidate 0.7.2 · read-only')
if args.snapshot:
    text=text.replace('Migration candidate 0.7.2 · read-only','Finance dashboard '+(PARENT.parent/'VERSION').read_text().strip()+' · Revision '+str(manifest['revision'])+' · read-only')
text=text.replace('Payment confirmations are unavailable for this source.','Inclusion determines how an item affects the plan. Payment confirmations are unavailable.').replace('Simulations require a calculated scenario.','Selected simulations are included in the calculation.')
# Move migration/comparison explanations to a tappable help section, not banners.
text=re.sub(r'<div class="migrationnotice">.*?</div>','',text,flags=re.S)
text=text.replace('<div class="notice" id="notice"></div>','')
text=text.replace('<div class="foot">','<div class="foot"><details class="candidatehelp"><summary>ⓘ Data and calculation notes</summary><p id="notice" aria-live="polite"></p>',1)
text=text.replace('</div></main><script id="status-draft"','</details></div></main><script id="status-draft"',1)
text=text.replace('<main>', '<main><p id="candidateIssues" role="alert" hidden></p>',1)
text=text.replace('</style>', '#finance-period-controls .candidatehelp summary{cursor:pointer;font-weight:600;color:inherit;padding:12px 0}#finance-period-controls .candidatehelp p{color:inherit}#finance-period-controls #candidateIssues:not([hidden]){color:var(--red);padding:12px 0}</style>',1)
text=text.replace('</style>',(PARENT/'apple-ui.css').read_text()+'</style>',1)
if archive is not None:
    payload=json.dumps(archive,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    text=text.replace('<script id="dashboard-data"', '<script id="personal-history-data" type="application/json">'+payload+'</script><script id="dashboard-data"',1)
    text=text.replace('</style>', '''
#finance-period-controls .historycoverage{font-size:.75em;color:var(--muted);font-weight:400}
#finance-period-controls .historydetails small{display:block;overflow-wrap:anywhere}
</style>''',1)
app=(PARENT/'app.js').read_text()
history_script=(PARENT/'history-view.js').read_text()
# Initialize the history overlay after the engine data and before the first render.
app=app.replace('past.onchange=changeRange;', history_script+'\npast.onchange=changeRange;',1)
app=app.replace("['large','Large expenses']", "['large','Large expenses'],['asset_release','Reallocation']")
app=app.replace("document.getElementById('notice').textContent=notice;","document.getElementById('notice').textContent=notice;const errors=issues.filter(i=>i.severity==='error');document.getElementById('candidateIssues').hidden=errors.length===0;document.getElementById('candidateIssues').textContent=errors.length?'Check calculation: '+[...new Set(errors.map(i=>i.code))].join(', '):'';")
app=app.replace("p.group==='Income'?", "(p.group==='Income'||p.group==='Asset reallocation')?")
if args.current_only:
    app=app.replace("dataSource()==='engine'?'Financial plan calculated from the selected snapshot.':'Stored Numbers reference from the current export.'","'Current plan using the confirmed rules.'")
else:
    app=app.replace('r.reference','comparisonValues(r)')
    app=app.replace("const DATA=", "function comparisonValues(r){return mode.value==='previous'?r.previous:r.reference;}\nconst DATA=")
    app=app.replace('Financial plan calculated from the selected snapshot.','Migration review. The previous Numbers data is available for comparison.')
    app=app.replace("'Stored Numbers reference from the current export.'", "(mode.value==='previous'?'Previous calculation engine.':'Stored Numbers reference from the export.')")
fx=(PARENT/'fixed-view.js').read_text().replace('Migration draft: ','Allocation: ').replace(' · scenario not calculated',' · calculated when selected')
fx=fx.replace("'<div class=\"fixedhistory\"><h3>Effective states</h3>", "'<div class=\"fixedhistory\"><p>Project: '+esc(p.project||'No project')+'</p><h3>Effective states</h3>")
lg=(PARENT/'large-view.js').read_text()
lg=lg.replace("'<div class=\"fixedhistory\"><h3>Exported item</h3>", "'<div class=\"fixedhistory\"><p>Project: '+esc(p.project||'No project')+(p.purpose?' · '+esc(p.purpose):'')+'</p><h3>Exported item</h3>")
lg=lg.replace("p.migration?'<p>Parked · planned value · date and allocation pending</p>':'')", "p.migration?'<p>'+esc(p.planning_mode==='simulation'?'Simulation '+p.migration.simulation_group:'Parked')+' · Planned value</p>':'')")
lg=lg.replace("Number(p.amount_eur)<0?'Expense':", "p.source_row===74?'Asset reallocation':Number(p.amount_eur)<0?'Expense':")
if args.snapshot:
    lg=lg.replace("parked:'Parked',simulation:'Simulation'", "parked:'Parked',simulation:'Simulation',excluded:'Excluded'")
    lg=lg.replace('function largeStatus(p){','function largeStatus(p){if(p.enabled===false)return \'excluded\';')
    lg=lg.replace("p.source_row===74?'Asset reallocation':", "p.kind==='asset_release'?'Asset reallocation':")
    lg=lg.replace('<td>Unrecorded</td>',"<td>'+esc(p.account||'Unassigned')+'</td>")
    fx=fx.replace("(c.shared?'Yes':'No')", "(c.shared===null?'Unrecorded':c.shared?'Yes':'No')")
    fx=fx.replace("simulation:'Simulation'", "simulation:'Simulation',excluded:'Excluded'")
    fx=fx.replace("if(status==='excluded')status='parked';return", "if(p.enabled===false)status='excluded';else if(status==='excluded')status='parked';return")
    fx+='''
const originalFixedHistory=fixedHistory;
fixedHistory=function(p){const result=originalFixedHistory(p).replace('<h3>Effective states</h3>','<h3>'+esc(p.name)+'</h3><h4>Effective states</h4>');return p.source.length?result:result.replace(/<details class="sourcehistory">[\\s\\S]*?<\\/details>/,'<p>New item · no source rows.</p>');};
'''
    lg+='''
largeDetails=function(p){
 const o=p.original;
 return '<div class="fixedhistory"><h3>'+esc(p.name)+'</h3><p>Project: '+esc(p.project||'No project')+'</p><h3>Current item</h3><div class="detailmetrics"><span>Total amount<b>'+money(p.amount_eur)+'</b></span><span>Person A share<b>'+money(Number(rat(p.shares.person_a)[0])/Number(rat(p.shares.person_a)[1]))+'</b></span><span>Person B share<b>'+money(Number(rat(p.shares.person_b)[0])/Number(rat(p.shares.person_b)[1]))+'</b></span></div><p>'+esc(p.enabled?'Included according to planning mode':'Excluded')+(p.scenario?' · Simulation '+esc(p.scenario):'')+'</p>'+(o?'<details class="sourcehistory"><summary>Source row · '+o.source_row+'</summary><div class="tablewrap"><table><thead><tr><th>Original name</th><th>Original amount</th><th>Original month</th><th>Person A share</th><th>Total share</th><th>Person B share</th></tr></thead><tbody><tr><td>'+esc(o.source_name)+'</td><td>'+esc(o.source_amount)+' €</td><td>'+(o.due?dateLabel(o.due):'Pending')+'</td>'+['person_a','household','person_b'].map(k=>'<td>'+(o.source_loads[k]===null?'Unrecorded':money(o.source_loads[k]))+'</td>').join('')+'</tr></tbody></table></div></details>':'<p>New item · no source row.</p>')+'</div>';
};
'''
code='\n'.join([app,(PARENT/'status-filters.js').read_text(),fx,lg])
code+='\n'+(PARENT/'transfers-view.js').read_text()
code+="\ninitStatusFilter('fixed',renderFixed);initStatusFilter('large',renderLarge);\n"+(PARENT/'common-controls.js').read_text().replace("let activeView='large'", "let activeView='dashboard'")
code+='''
const CANDIDATE=JSON.parse(document.getElementById('candidate-scenarios').textContent);
const baseEntries=Object.fromEntries(Object.entries(DATA.scopes).map(([scope,value])=>[scope,value.rows.map(r=>r.entries)]));
DATA.positions=CANDIDATE.variant_positions;
function exactMoney(value){const [n,d]=rat(value);const sign=n<0n?-1n:1n;const a=n<0n?-n:n;const cents=sign*((2n*a*100n+d)/(2n*d));return String(cents<0n?'-':'')+String((cents<0n?-cents:cents)/100n)+'.'+String((cents<0n?-cents:cents)%100n).padStart(2,'0');}
function selectScenarios(){
 const selected=Array.from(document.querySelectorAll('[data-scenario]')).filter(x=>x.checked).map(x=>x.dataset.scenario).sort();
 const key=selected.join('|')||'Basis',variant=CANDIDATE.variants[key];
 for(const [name,data] of Object.entries(DATA.scopes))data.rows.forEach((row,i)=>{const [values,bar,soll,deviation,extra,cumulative]=variant[name][i];CANDIDATE.metric_keys.forEach((k,j)=>{row.amounts_exact[k]=values[j];row.amounts[k]=exactMoney(values[j]);});row.bar=bar;row.soll=soll;row.cumulative_change=cumulative;row.deviation=deviation;row.entries=baseEntries[name][i].concat(extra);});
 document.getElementById('scenarioCaption').textContent=selected.length?'Base plan + '+selected.join(' + '):'Base plan · no scenario selected';
 const summary=document.getElementById('activeScenarioSummary');summary.hidden=!selected.length;summary.textContent=selected.length?'Additional scenarios: '+selected.join(' + '):'';
 render();renderFixed();renderLarge();renderTransfers();
}
document.querySelectorAll('[data-scenario]').forEach(input=>input.onchange=selectScenarios);
selectScenarios();
'''
text=text.replace('{{APP_CODE}}',code.replace('document.','ui.'))
text=text.replace('<script>(()=>','<script id="candidate-scenarios" type="application/json">'+json.dumps(bundle,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')+'</script><script>(()=>')
assert '{{' not in text
import sys
sys.path.insert(0,str(PARENT.parent/'ui/shared'))
from framework import enhance
text=enhance(text)
if args.inline:assert len(text.encode())<1000000,len(text.encode())
if args.inline:args.inline.write_text(text)
output=args.output or DEFAULT_OUTPUT
output.write_text('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Finance dashboard</title>'+text+'</html>')
print('Built candidate review:',len(text.encode()),'bytes; all data embedded, no network requests.')
