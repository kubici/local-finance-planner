"""Reuse accepted UI with separate candidate data and local scenario selection."""
from pathlib import Path
import json
import argparse
import re
import hashlib

ROOT=Path(__file__).resolve().parent
PARENT=ROOT.parent
load=lambda p:json.loads(p.read_text())
parser=argparse.ArgumentParser()
parser.add_argument('--inline',type=Path)
parser.add_argument('--snapshot',type=Path)
parser.add_argument('--output',type=Path)
parser.add_argument('--history',type=Path)
parser.add_argument('--history-sha256')
parser.add_argument('--current-only',action='store_true')

args=parser.parse_args()
if args.output and args.output.suffix.lower()!='.html':parser.error('--output muss eine HTML-Datei sein')
if args.snapshot:
    if not args.output:parser.error('--snapshot benötigt --output; validierte Ansicht wird nicht überschrieben')
    if args.output.resolve()==(ROOT/'Finanzdashboard_Migrationskandidat.html').resolve():
        parser.error('VALIDATED_REVIEW_PROTECTED: anderen Ausgabepfad wählen')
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
        parser.error('--history benötigt --snapshot und --history-sha256')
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
    controls=controls.replace('{{'+token+'}}',''.join(f'<option value="{v}">{v} Monate</option>' for v in choices))
for token,name in [('FIXED_STATUS_FILTER','fixed-status-filter.html'),('LARGE_STATUS_FILTER','large-status-filter.html')]:controls=controls.replace('{{'+token+'}}',(PARENT/name).read_text())
controls=controls.replace('Engine-Kandidat</option>','Migrationskandidat</option><option value="previous">Bisherige Engine</option>')
if args.snapshot:
    controls=controls.replace('Migrationskandidat</option>','Arbeitskopie</option>')
    for kind in ['large','fixed']:
        at=controls.index('<fieldset>',controls.index('id="'+kind+'Filter"'))
        end=controls.index('</fieldset>',at)
        controls=controls[:end]+'<label><input type="checkbox" data-status-filter="'+kind+'" data-label="Ausgeschlossen" value="excluded">Ausgeschlossen</label>'+controls[end:]
# Folding acts on one list, so place it in that list's own header.
for title,close_id,open_id in [('Detailansicht','closeAll','openAll'),('Fixkosten','fixedCloseAll','fixedOpenAll'),('Große Ausgaben','largeCloseAll','largeOpenAll')]:
    pattern=r'<div class="expandtools"><button id="'+close_id+r'".*?</div>'
    match=re.search(pattern,controls,re.S)
    assert match,close_id
    actions=match.group(0).replace('class="expandtools"','class="expandtools" role="group" aria-label="'+title+' auf- und zuklappen"')
    controls=controls[:match.start()]+controls[match.end():]
    header=r'(<div class="panelhead">\s*<div><h2>'+re.escape(title)+r'</h2><p>.*?</p></div>)(\s*</div>)'
    text,count=re.subn(header,lambda m:m.group(1)+actions+m.group(2),text,count=1,flags=re.S)
    assert count==1,title
portable = base.get('data_origin') == 'portable-v1'
names = []
if not portable:
    from legacy_profile import SCENARIOS
    names = (SCENARIOS[0], SCENARIOS[2], SCENARIOS[1])
scenario='<section class="workspacecontrols scenarioModules" aria-label="Simulationen"><strong>Basisplanung</strong><div class="moduleList">'+''.join('<label class="check"><span><strong>'+name+'</strong><small>Hinterlegte Planung</small></span><input type="checkbox" data-scenario="'+name+'" aria-label="'+name+'"/><span class="switchState" aria-hidden="true"></span></label>' for name in names)+'</div><p class="periodcaption" id="scenarioCaption" aria-live="polite">Keine Simulation einbezogen</p></section>'
if portable:
    scenario='<p id="scenarioCaption" hidden></p>'
controls+='<div id="transfersControls" hidden></div>'
if not args.current_only:
    text=text.replace('</header>', '<label class="datasource">Datenbestand<select id="mode"><option value="engine">Aktueller Finanzplan</option><option value="previous">Bisherige Engine</option><option value="numbers">Numbers-Referenz</option></select></label></header>',1)
text=text.replace('</nav><main>', '<button type="button" data-view="transfers" aria-pressed="false">Überweisungen</button></nav><main>',1)
transfer_panel=(PARENT/'transfers-view.html').read_text()
text=text.replace('<div class="foot">',transfer_panel+'<div class="foot">',1)
text=text.replace('{{COMMON_CONTROLS}}',controls+'<p id="activeScenarioSummary" class="periodcaption" role="status" hidden></p>')
if portable:
    text=re.sub(r'(<div class="foot">).*?<br>',r'\1Planungsdaten dieser Instanz.<br>',text,count=1,flags=re.S)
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
text=text.replace('Prototyp 0.6 · nur Ansicht','Migrationskandidat 0.7.2 · nur Ansicht')
if args.snapshot:
    text=text.replace('Migrationskandidat 0.7.2 · nur Ansicht','Finanzdashboard '+(PARENT.parent/'VERSION').read_text().strip()+' · Revision '+str(manifest['revision'])+' · nur Ansicht')
text=text.replace('Ein Zahlungsnachweis und Konten sind in dieser Quelle nicht gepflegt.','Zahlungen werden nicht erfasst; die Einbeziehung steuert den Einfluss auf die Planung.').replace('Simulationen benötigen ein berechnetes Szenario.','Simulationen werden bei Auswahl mitgerechnet.')
text=text.replace('Ungeklärte Datenentscheidungen bleiben offen; keine zusätzlichen Gesprächskorrekturen angewendet.','Bestätigte Gesprächsentscheidungen angewandt; offene Wohnalternativen und jährliche Fälligkeitstage bleiben ausgenommen.')
# Move migration/comparison explanations to a tappable help section, not banners.
text=re.sub(r'<div class="migrationnotice">.*?</div>','',text,flags=re.S)
text=text.replace('<div class="notice" id="notice"></div>','')
text=text.replace('<div class="foot">','<div class="foot"><details class="candidatehelp"><summary>ⓘ Hinweise zu Daten und Berechnung</summary><p id="notice" aria-live="polite"></p>',1)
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
app=app.replace("['large','Große Ausgaben']", "['large','Große Ausgaben'],['asset_release','Umschichtung']")
app=app.replace("document.getElementById('notice').textContent=notice;","document.getElementById('notice').textContent=notice;const errors=issues.filter(i=>i.severity==='error');document.getElementById('candidateIssues').hidden=errors.length===0;document.getElementById('candidateIssues').textContent=errors.length?'Berechnung prüfen: '+[...new Set(errors.map(i=>i.code))].join(', '):'';")
app=app.replace("p.group==='Einkommen'?", "(p.group==='Einkommen'||p.group==='Vermögensumschichtung')?")
if args.current_only:
    app=app.replace("dataSource()==='engine'?'Engine-Kandidat aus dem neuen Export. Q4 2026 abgeglichen; längere Historie und Planung noch nicht vollständig validiert.':'Gespeicherte Numbers-Referenz aus dem neuen Export.'","'Aktueller Finanzplan mit bestätigten Planregeln.'")
else:
    app=app.replace('r.reference','comparisonValues(r)')
    app=app.replace("const DATA=", "function comparisonValues(r){return mode.value==='previous'?r.previous:r.reference;}\nconst DATA=")
    app=app.replace('Engine-Kandidat aus dem neuen Export. Q4 2026 abgeglichen; längere Historie und Planung noch nicht vollständig validiert.','Migrationskandidat: bestätigte Regeln berechnet; neue Zahlen zur Prüfung. Die Numbers-Referenz enthält bewusst abweichende Altwerte.')
    app=app.replace("'Gespeicherte Numbers-Referenz aus dem neuen Export.'", "(mode.value==='previous'?'Bisherige Engine vor Migration.':'Gespeicherte Numbers-Referenz aus dem Export.')")
fx=(PARENT/'fixed-view.js').read_text().replace('Migrationsentwurf: ','Zuordnung: ').replace(' · Szenario noch nicht berechnet',' · optional berechnet')
fx=fx.replace("'<div class=\"fixedhistory\"><h3>Gültige Zustände</h3>", "'<div class=\"fixedhistory\"><p>Projekt: '+esc(p.project||'Kein Projekt')+'</p><h3>Gültige Zustände</h3>")
lg=(PARENT/'large-view.js').read_text()
lg=lg.replace("'<div class=\"fixedhistory\"><h3>Eintrag im Export</h3>", "'<div class=\"fixedhistory\"><p>Projekt: '+esc(p.project||'Kein Projekt')+(p.purpose?' · '+esc(p.purpose):'')+'</p><h3>Eintrag im Export</h3>")
lg=lg.replace("p.migration?'<p>Geparkt · Planwert · Datum und Zuordnung noch offen</p>':'')", "p.migration?'<p>'+esc(p.planning_mode==='simulation'?'Simulation '+p.migration.simulation_group:'Geparkt')+' · Planwert</p>':'')")
lg=lg.replace("Number(p.amount_eur)<0?'Ausgabe':", "p.source_row===74?'Vermögensumschichtung':Number(p.amount_eur)<0?'Ausgabe':")
if args.snapshot:
    lg=lg.replace("parked:'Geparkt',simulation:'Simulation'", "parked:'Geparkt',simulation:'Simulation',excluded:'Ausgeschlossen'")
    lg=lg.replace('function largeStatus(p){','function largeStatus(p){if(p.enabled===false)return \'excluded\';')
    lg=lg.replace("p.source_row===74?'Vermögensumschichtung':", "p.kind==='asset_release'?'Vermögensumschichtung':")
    lg=lg.replace('<td>Nicht gepflegt</td>',"<td>'+esc(p.account||'Nicht zugeordnet')+'</td>")
    fx=fx.replace("(c.shared?'Ja':'Nein')", "(c.shared===null?'Nicht gepflegt':c.shared?'Ja':'Nein')")
    fx=fx.replace("simulation:'Simulation'", "simulation:'Simulation',excluded:'Ausgeschlossen'")
    fx=fx.replace("if(status==='excluded')status='parked';return", "if(p.enabled===false)status='excluded';else if(status==='excluded')status='parked';return")
    fx+='''
const originalFixedHistory=fixedHistory;
fixedHistory=function(p){const result=originalFixedHistory(p).replace('<h3>Gültige Zustände</h3>','<h3>'+esc(p.name)+'</h3><h4>Gültige Zustände</h4>');return p.source.length?result:result.replace(/<details class="sourcehistory">[\\s\\S]*?<\\/details>/,'<p>Neu angelegt · keine historischen Originalzeilen.</p>');};
'''
    lg+='''
largeDetails=function(p){
 const o=p.original;
 return '<div class="fixedhistory"><h3>'+esc(p.name)+'</h3><p>Projekt: '+esc(p.project||'Kein Projekt')+'</p><h3>Aktueller Eintrag</h3><div class="detailmetrics"><span>Gesamtbetrag<b>'+money(p.amount_eur)+'</b></span><span>Person A-Anteil<b>'+money(Number(rat(p.shares.person_a)[0])/Number(rat(p.shares.person_a)[1]))+'</b></span><span>Person B-Anteil<b>'+money(Number(rat(p.shares.person_b)[0])/Number(rat(p.shares.person_b)[1]))+'</b></span></div><p>'+esc(p.enabled?'Einbezogen gemäß Planungsmodus':'Ausgeschlossen')+(p.scenario?' · Simulation '+esc(p.scenario):'')+'</p>'+(o?'<details class="sourcehistory"><summary>Originalzeile · '+o.source_row+'</summary><div class="tablewrap"><table><thead><tr><th>Originalname</th><th>Originalbetrag</th><th>Originalmonat</th><th>Person A Last</th><th>Gesamtlast</th><th>Person B Last</th></tr></thead><tbody><tr><td>'+esc(o.source_name)+'</td><td>'+esc(o.source_amount)+' €</td><td>'+(o.due?dateLabel(o.due):'Offen')+'</td>'+['person_a','household','person_b'].map(k=>'<td>'+(o.source_loads[k]===null?'Nicht gepflegt':money(o.source_loads[k]))+'</td>').join('')+'</tr></tbody></table></div></details>':'<p>Neu angelegt · keine historische Originalzeile.</p>')+'</div>';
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
 document.getElementById('scenarioCaption').textContent=selected.length?'Basis + '+selected.join(' + '):'Basisplanung · keine Simulation einbezogen';
 const summary=document.getElementById('activeScenarioSummary');summary.hidden=!selected.length;summary.textContent=selected.length?'Zusätzliche Szenarien: '+selected.join(' + '):'';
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
output=args.output or ROOT/'Finanzdashboard_Migrationskandidat.html'
output.write_text('<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Finanzdashboard</title>'+text+'</html>')
print('Built candidate review:',len(text.encode()),'bytes; all data embedded, no network requests.')
