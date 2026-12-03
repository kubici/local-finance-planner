const DATA=JSON.parse(document.getElementById('dashboard-data').textContent);
const money=v=>v===null||v===undefined?'—':Number(v).toLocaleString('de-DE',{style:'currency',currency:'EUR'});
const label=m=>new Date(m+'T12:00:00').toLocaleDateString('de-DE',{month:'long',year:'numeric'});
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const percent=(a,b)=>Number(b)?(Number(a)/Number(b)).toLocaleString('de-DE',{style:'percent',maximumFractionDigits:1}):'—';
const columns=[['remaining','Saldo'],['income','Einkommen'],['fixed','Fixkosten'],['variable','Variabel'],['savings','Sparplan'],['large','Große Ausgaben']];
let scope='household',selectedMonth=null,compareSoll=false;const expanded=new Set(),collapsedYears=new Set();
const all=DATA.scopes.household.rows;
const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin',year:'numeric',month:'2-digit'}).format(new Date())+'-01';
const current=all.findIndex(r=>r.month===today);const currentIndex=current<0?all.findIndex(r=>r.month===DATA.current):current;
const past=document.getElementById('past'),future=document.getElementById('future'),mode=document.getElementById('mode');
function dataSource(){return mode?.value ?? 'engine';}
function calendarMonthOffset(month,offset){const total=Number(month.slice(0,4))*12+Number(month.slice(5,7))-1+offset;return String(Math.floor(total/12)).padStart(4,'0')+'-'+String(total%12+1).padStart(2,'0')+'-01';}
function selectedPeriod(anchor=today){return {start:calendarMonthOffset(anchor,-Number(past.value)),end:calendarMonthOffset(anchor,Number(future.value))};}
const defaultPastOptions = past.innerHTML;

function syncPastOptions(requested = Number(past.value)) {
 if (document.getElementById('dashboardView').hidden) {
  if (past.innerHTML !== defaultPastOptions) past.innerHTML = defaultPastOptions;
  const offsets = [...past.options].map(option => Number(option.value));
  past.value = String(offsets.filter(offset => offset <= requested).at(-1) ?? offsets[0]);
  return;
 }
 const earliest = historicalRows().reduce((first,row) => row.month < first ? row.month : first, DATA.scopes[scope].rows[0].month);
 const monthNumber = month => Number(month.slice(0,4))*12 + Number(month.slice(5,7));
 const max = monthNumber(all[currentIndex].month) - monthNumber(earliest);
 const selected = Math.min(requested, max);
 const offsets = new Set([0, ...Array.from({length:Math.min(12,max)}, (_,i)=>i+1), selected, max]);
 if (max > 18) offsets.add(18);
 for (let offset=24;offset<max;offset+=12) offsets.add(offset);
 const optionLabel = offset => {
  if (offset === max && max > 0) return 'Bis '+label(earliest);
  if (offset >= 24 && offset%12 === 0) return offset/12+' Jahre';
  return offset+(offset===1?' Monat':' Monate');
 };
 const options = [...offsets].sort((a,b)=>a-b).map(offset=>'<option value="'+offset+'">'+optionLabel(offset)+'</option>').join('');
 if (past.innerHTML !== options) past.innerHTML = options;
 past.value = String(selected);
}
const personToggles = Array.from(document.querySelectorAll('button[data-bar-person]'));
const personNames = {person_a:'Person A', person_b:'Person B'};
const visiblePeople = new Set();

function personPoints(rows) {
 for (const toggle of personToggles) toggle.hidden = scope !== 'household' || dataSource() !== 'engine';
 if (scope !== 'household' || dataSource() !== 'engine') return [];
 return [...visiblePeople].map(person => {
  const values = new Map((DATA.scopes[person]?.rows || []).map(row => [row.month, row]));
  const archive = historyRows.get(person);
  return {person, points:rows.map(({month})=>{
   const row = values.get(month);
   if (row?.bar != null) {
    const provenance = {derived_ist:'IST · abgeleitet',derived_soll:'SOLL · abgeleitet',derived_mixed:'Gemischt · abgeleitet'};
    return {value:row.bar, origin:provenance[row.balance_origin] ?? (row.ist == null?'SOLL':'IST'),
            observed:row.ist != null, archived:false};
   }
   const saved = archiveValue(archive?.get(month) || {},'bar');
   return saved ? {value:saved.amount, origin:historyTypes[saved.type]+' · historisch',
                   observed:saved.type==='observed', archived:true} : null;
  })};
 });
}

function chartScale(rows, people){
 const combined=rows.flatMap(r=>compareSoll?[balance(r),planned(r)]:[balance(r)]);
 const values=[...combined,...people.flatMap(series=>series.points.map(point=>point?.value))].filter(v=>v!=null).map(Number);
 const low=values.length?Math.min(...values):0,high=values.length?Math.max(...values):0,padding=Math.max((high-low)*.08,500);
 const span=high-low+2*padding,raw=span/5,power=10**Math.floor(Math.log10(raw));
 const step=Math.max(1000,[1,2,2.5,5,10].map(x=>x*power).find(x=>x>=raw));
 return {min:Math.floor((low-padding)/step)*step,max:Math.ceil((high+padding)/step)*step,step};
}
function rat(s){const [a,b='1']=String(s).split('/');return [BigInt(a),BigInt(b)]}
function sumExact(rows,k){let n=0n,d=1n;for(const r of rows){const [a,b]=rat(r.amounts_exact[k]);n=n*b+a*d;d*=b;const gcd=(x,y)=>{x=x<0n?-x:x;while(y){[x,y]=[y,x%y]}return x};const g=gcd(n,d);n/=g;d/=g}const sign=n<0n?-1n:1n;n=n<0n?-n:n;const cents=sign*((2n*n*100n+d)/(2n*d));return Number(cents)/100}
function rowData(r){if(r.archive)return archiveAmounts(r);return dataSource()==='engine'?r.amounts:r.reference}
function planned(r){
 if(r.archive)return archiveValue(r,'bar',['planned','calculated'])?.amount ?? null;
 if(archiveBarMode() && DATA.scopes[scope].balance_known===false)return null;
 return dataSource()==='engine'?(r.soll??r.cumulative_change):r.reference.soll}
function signedEntries(r){return r.entries.map(([id,v])=>{const p=DATA.positions[id],value=p.group==='Einkommen'?Number(v):-Number(v);return {id,p,value}}).sort((a,b)=>{const rank=v=>v>0?0:v<0?1:2;return rank(a.value)-rank(b.value)||(a.value>0?b.value-a.value:a.value-b.value)||a.p.name.localeCompare(b.p.name,'de')});}
function balance(r){
 if(r.archive)return archiveValue(r,'bar')?.amount ?? null;
 if(archiveBarMode() && DATA.scopes[scope].balance_known===false)return null;
 return dataSource()==='engine'?(r.bar??r.cumulative_change):r.reference.bar}
function status(r){if(r.archive){const item=archiveValue(r,'bar');return '<span class="tag">Archiv'+(item?' · '+historyTypes[item.type]:'')+'</span>';}const values=dataSource()==='engine'?r:r.reference;const origin=values?.balance_origin;if(origin==='derived_mixed')return '<span class="tag" title="Abgeleitet aus einem IST- und einem SOLL-Stand; kein gemeinsamer IST-Stichtag">Gemischt · abgeleitet</span>';if(origin==='derived_soll')return '<span class="tag" title="SOLL: gemeinsam minus individueller Stand">SOLL · abgeleitet</span>';if(DATA.scopes[scope].balance_known===false)return '<span class="tag" title="Anfangsbestand unbekannt; kumulierter Saldo, kein Kontostand">Saldo</span>';const ist=dataSource()==='engine'?r.ist:r.reference.ist,soll=dataSource()==='engine'?r.soll:r.reference.soll;if(ist===null)return '<span class="tag">SOLL</span>';const delta=Number(ist)-Number(soll);const text=Number(soll)===0?money(delta):percent(delta,Math.abs(Number(soll)));const hint='Abweichung IST − SOLL: '+(delta>0?'+':'')+money(delta);return '<span tabindex="0" title="'+esc(hint)+'" aria-label="'+esc(hint)+'" class="tag '+(delta>0?'actual':delta<0?'bad':'neutral')+'">IST '+(delta>0?'+':'')+text+(origin==='derived_ist'?' · abgeleitet':'')+'</span>'}
function details(r){if(r.archive)return archiveDetails(r);const ist=dataSource()==='engine'?r.ist:r.reference.ist,soll=dataSource()==='engine'?r.soll:r.reference.soll;return '<div class="detailbox"><div class="detailmetrics"><span>'+(DATA.scopes[scope].balance_known===false?'SOLL-Kontostand unbekannt':'SOLL zum Monatsende')+'<b>'+money(soll)+'</b></span><span>IST zum Monatsende<b>'+(ist===null?'Nicht erfasst':money(ist))+'</b></span><span>Abweichung IST − SOLL<b>'+(soll===null?'Anfangsbestand unbekannt':ist===null?'Kein IST erfasst':money(Number(ist)-Number(soll)))+'</b></span></div><p>Die folgenden Positionen zeigen die Engine-Berechnung.</p><div class="tablewrap"><table class="detailtable"><thead><tr><th>Position</th><th>Monatsbetrag</th><th>Art</th><th>Konto</th></tr></thead><tbody>'+signedEntries(r).map(({p,value})=>{return '<tr><td>'+esc(p.name)+'</td><td class="'+(value<0?'negative':'incomevalue')+'">'+money(value)+'</td><td>'+esc(p.group)+'</td><td>'+esc(p.account)+'</td></tr>'}).join('')+'</tbody></table></div></div>'}
let chartWidth=0;
function draw(rows){
 const target=document.getElementById('chart');
 chartWidth=target.clientWidth;
 const W=Math.max(280,chartWidth-40),H=310,L=82,R=32,T=24,B=76;
 const people=personPoints(rows);
 const axis=chartScale(rows,people),axisMin=axis.min,axisMax=axis.max;
 const monthNumber=m=>Number(m.slice(0,4))*12+Number(m.slice(5,7));
 const first=monthNumber(rows[0].month),span=monthNumber(rows.at(-1).month)-first;
 const xx=i=>span?L+(monthNumber(rows[i].month)-first)*(W-L-R)/span:(W+L-R)/2,yy=v=>T+(axisMax-v)/(axisMax-axisMin)*(H-T-B);
 const capacity=Math.max(4,Math.floor((W-L-R)/38)),stride=[1,2,3,6,12,24].find(n=>Math.ceil(rows.length/n)<=capacity)||24;
 document.getElementById('chartSubtitle').textContent='Adaptive Skala · '+money(axisMin)+' bis '+money(axisMax)+' · Schritte von '+money(axis.step);
 let chosen=rows.findIndex(r=>r.month===selectedMonth);if(chosen<0){chosen=rows.findIndex(r=>r.month===all[currentIndex].month);if(chosen<0)chosen=0;selectedMonth=rows[chosen].month;}
 let svg='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="'+(!archiveBarMode()&&DATA.scopes[scope].balance_known===false?'Kumulierte Salden':'BAR-Verlauf')+', monatliche Werte auswählbar">';
 for(let v=axisMin;v<=axisMax;v+=axis.step){const y=yy(v);svg+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+y+'" y2="'+y+'" stroke="#e3e9f0"/><text x="'+(L-10)+'" y="'+(y+5)+'" text-anchor="end">'+v.toLocaleString('de-DE',{maximumFractionDigits:0})+' €</text>';}
 const contiguous=(a,b)=>Boolean(a.archive)===Boolean(b.archive) &&
      monthNumber(b.month)-monthNumber(a.month)===1 &&
      (!a.archive || sameArchiveSeries(archiveValue(a,'bar'),archiveValue(b,'bar')));
 const observed=r=>r.archive?archiveValue(r,'bar')?.type==='observed':(dataSource()==='engine'?r.ist:r.reference.ist)!==null;
 if(!rows.some(r=>r.archive) && rows.every(r=>balance(r)!=null)){
  const area=rows.map((r,i)=>(i?'L':'M')+xx(i)+' '+yy(Number(balance(r)))).join(' ')+' L'+xx(rows.length-1)+' '+(H-B)+' L'+xx(0)+' '+(H-B)+' Z';
  svg+='<defs><linearGradient id="bar-area-compact" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stop-color="#245ad5" stop-opacity=".12"/><stop offset="100%" stop-color="#245ad5" stop-opacity=".01"/></linearGradient></defs><path d="'+area+'" fill="url(#bar-area-compact)"/>';
 }
 if(compareSoll){
  const path=rows.map((r,i)=>{const value=planned(r),prev=rows[i-1];
   if(value==null)return '';
   const connected=prev && planned(prev)!=null && Boolean(prev.archive)===Boolean(r.archive) &&
       monthNumber(r.month)-monthNumber(prev.month)===1 &&
       (!r.archive || sameArchiveSeries(archiveValue(prev,'bar',['planned','calculated']),archiveValue(r,'bar',['planned','calculated'])));
   return (connected?'L':'M')+xx(i)+' '+yy(Number(value));
  }).join(' ');
  svg+='<path class="sollcomparison" d="'+path+'" fill="none" stroke="#aa6410" stroke-width="2" stroke-dasharray="3 4"/>';
 }
 for(let i=1;i<rows.length;i++){
  const previous=rows[i-1],r=rows[i],a=balance(previous),b=balance(r);
  if(a==null || b==null || !contiguous(previous,r))continue;
  svg+='<line x1="'+xx(i-1)+'" y1="'+yy(Number(a))+'" x2="'+xx(i)+'" y2="'+yy(Number(b))+'" stroke="#245ad5" stroke-width="2.5" stroke-linecap="round" '+(!observed(r)?'stroke-dasharray="6 5"':'')+'/>';
 }
 rows.forEach((r,i)=>{
  const value=balance(r);
  if(value!=null)svg+='<circle cx="'+xx(i)+'" cy="'+yy(Number(value))+'" r="'+(rows.length>24?2:5)+'" fill="'+(observed(r)?'#245ad5':'white')+'" stroke="#245ad5" stroke-width="2"/>';
  const index=Number(r.month.slice(5,7));
  if(stride===1||((index-1)%stride===0&&i<rows.length-1))svg+='<text x="'+xx(i)+'" y="'+(H-46)+'" text-anchor="'+(i===0?'start':i===rows.length-1?'end':'middle')+'">'+new Date(r.month+'T12:00:00').toLocaleDateString('de-DE',{month:'short'})+'</text>';
 });
 for (const {person, points} of people) {
  svg+='<g data-bar-person="'+person+'" class="personbar" aria-hidden="true">';
  points.forEach((point,i)=>{
   if (!point) return;
   const previous = points[i-1];
   const y=yy(Number(point.value));
   if (previous && point.archived===previous.archived &&
       monthNumber(rows[i].month)-monthNumber(rows[i-1].month)===1) {
    svg+='<line x1="'+xx(i-1)+'" y1="'+yy(Number(previous.value))+'" x2="'+xx(i)+'" y2="'+y+'" stroke-width="2" '+(point.observed?'':'stroke-dasharray="4 4"')+'/>';
   }
   svg+='<circle cx="'+xx(i)+'" cy="'+y+'" r="'+(rows.length>24?2:4)+'" fill="none" stroke-width="2"/>';
  });
  svg+='</g>';
 }
 const bands={};rows.forEach((r,i)=>(bands[r.month.slice(0,4)]??=[]).push(i));Object.entries(bands).forEach(([year,indices])=>{const start=xx(indices[0]),end=xx(indices.at(-1));svg+='<line x1="'+start+'" x2="'+end+'" y1="'+(H-30)+'" y2="'+(H-30)+'" stroke="#e3e9f0"/><text class="chartyear" x="'+((start+end)/2)+'" y="'+(H-10)+'" text-anchor="middle">'+year+'</text>';});
 svg+='<line id="chartGuide" x1="'+xx(chosen)+'" x2="'+xx(chosen)+'" y1="'+T+'" y2="'+(H-B)+'" stroke="#8291a4"/><circle id="chartSelected" cx="'+xx(chosen)+'" cy="'+yy(Number(balance(rows[chosen])))+'" r="8" fill="white" stroke="#245ad5" stroke-width="3"/><rect id="chartHit" x="'+(L-20)+'" y="'+T+'" width="'+(W-L-R+40)+'" height="'+(H-T-B)+'" fill="transparent" class="cursor-interaction"/></svg>';
 target.innerHTML=svg+'<div class="chartselection"><label for="chartMonth" id="chartValue" aria-live="polite"></label><input id="chartMonth" type="range" min="0" max="'+(rows.length-1)+'" step="1" value="'+chosen+'" aria-label="Monat im BAR-Verlauf auswählen"'+(rows.length===1?' disabled':'')+'/><small>Achsenbeschriftung '+(stride===1?'monatlich':'alle '+stride+' Monate')+' · alle Monatswerte antippbar</small></div>';
 const slider=document.getElementById('chartMonth');
 function selectPoint(i){
  i=Math.max(0,Math.min(rows.length-1,i));
  const r=rows[i];
  selectedMonth=r.month;slider.value=String(i);
  const individual = people.map(({person,points})=>{
   const point=points[i];
   return personNames[person]+' '+(point?money(point.value)+' · '+point.origin:'nicht erfasst');
  });
  const primary=(people.length?'Gemeinsam ':'')+money(balance(r));
  const amounts=individual.map(value=>'<span class="personbar-value">'+esc(value)+'</span>').join(' ');
  document.getElementById('chartValue').innerHTML='<strong>'+label(r.month)+' · '+primary+'</strong> '+status(r)+(compareSoll?' <span class="sollvalue">SOLL '+money(planned(r))+'</span>':'')+(amounts?' · '+amounts:'');
  slider.setAttribute('aria-valuetext',[label(r.month),primary,...individual].join(' · '));
  document.getElementById('chartGuide').setAttribute('x1',xx(i));
  document.getElementById('chartGuide').setAttribute('x2',xx(i));
  document.getElementById('chartSelected').setAttribute('cx',xx(i));
  document.getElementById('chartSelected').setAttribute('cy',yy(Number(balance(r))));
  document.getElementById('chartSelected').setAttribute('fill',observed(r)?'#245ad5':'white');
  document.getElementById('chartSelected').style.visibility=balance(r)==null?'hidden':'visible';
 }
 slider.oninput=()=>selectPoint(Number(slider.value));document.getElementById('chartHit').onclick=e=>{const box=target.querySelector('svg').getBoundingClientRect(),x=(e.clientX-box.left)*W/box.width;const closest=rows.reduce((best,_,i)=>Math.abs(xx(i)-x)<Math.abs(xx(best)-x)?i:best,0);selectPoint(closest);};selectPoint(chosen);
}
function head(){return '<thead><tr><th>Zeitraum</th><th>'+(DATA.scopes[scope].balance_known===false?'Kumul. Saldo':'BAR')+'</th><th>Stand</th>'+columns.map(([k,l])=>'<th>'+l+'</th>').join('')+'</tr></thead>'}
function cells(a){return columns.map(([k])=>'<td class="'+(k==='remaining'?(Number(a[k])<0?'negative':'positive'):'')+'">'+money(a[k])+'</td>').join('')}
function summaryTable(rows,title){const totals=Object.fromEntries(columns.map(([k])=>[k,reportTotal(rows,k)]));return '<tr class="total"><td>'+title+'</td><td class="bar">'+money(balance(rows.at(-1)))+'</td><td>Endstand</td>'+cells(totals)+'</tr><tr class="percent"><td>Anteil am Einkommen</td><td>—</td><td>—</td>'+columns.map(([k])=>'<td>'+percent(totals[k],totals.income)+'</td>').join('')+'</tr>'}
function render(){const known=DATA.scopes[scope].balance_known!==false;if(mode){for(const o of mode.options)o.disabled=o.value!=='engine'&&!DATA.scopes[scope].rows[0][o.value==='previous'?'previous':'reference'];if([...mode.options].find(o=>o.value===mode.value)?.disabled)mode.value='engine';}syncPastOptions();updatePeriodCaption();document.getElementById('balanceTitle').textContent=known||archiveBarMode()?'BAR im Verlauf':'Kumulierte Salden im Verlauf';const context=document.getElementById('balanceContext');const derived=DATA.scopes[scope].balance_derivation;context.hidden=known&&!derived;context.textContent=derived?'BAR abgeleitet: Gemeinsam − Person A. IST nur wenn beide Ausgangsstände als IST vorliegen; bei einer Mischung ist der Stand als gemischt gekennzeichnet. Keine separate Kontobeobachtung.':known?'':'Person B · Berechnet ab '+label(DATA.scopes[scope].change_since)+'. Der BAR-Anfangsbestand ist unbekannt. Die Kurve summiert geplante monatliche Salden ab diesem Datum und zeigt keinen Kontostand. Daten noch zu validieren.';document.getElementById('sollLegend').hidden=!compareSoll;const rows=reportRows(),last=rows.at(-1);const totals=Object.fromEntries(columns.map(([k])=>[k,reportTotal(rows,k)]));document.querySelectorAll('[data-scope]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.scope===scope));let notice=dataSource()==='engine'?'Engine-Kandidat aus dem neuen Export. Q4 2026 abgeglichen; längere Historie und Planung noch nicht vollständig validiert.':'Gespeicherte Numbers-Referenz aus dem neuen Export.';notice+=' Angezeigter Zeitraum: '+label(rows[0].month)+' – '+label(last.month)+'.';if(current<0)notice+=' Aktueller Monat liegt außerhalb des geladenen Horizonts; angezeigt wird der Stand '+label(DATA.current)+'.';const issues=rows.flatMap(r=>r.issues);if(issues.length)notice+=' Engine meldet '+issues.length+' Hinweise: '+[...new Set(issues.map(x=>x.code))].join(', ')+'.';document.getElementById('notice').textContent=notice;document.getElementById('metrics').innerHTML=[[known||archiveBarMode()?'BAR am Zeitraumende':'Kumulierter Saldo seit Planbeginn',money(balance(last)),label(last.month),true],['Saldo im Zeitraum',money(totals.remaining),percent(totals.remaining,totals.income)+' des Einkommens'],['Sparplan im Zeitraum',money(totals.savings),percent(totals.savings,totals.income)+' des Einkommens'],['Fixkosten im Zeitraum',money(totals.fixed),percent(totals.fixed,totals.income)+' des Einkommens']].map(([l,v,n,p])=>'<article class="metric '+(p?'primary':'')+'"><div class="label">'+l+'</div><div class="value">'+v+'</div><small>'+n+'</small></article>').join('');draw(rows);const groups={};rows.forEach(r=>(groups[r.month.slice(0,4)]??=[]).push(r));document.getElementById('years').innerHTML='<div class="tablewrap"><table class="planningtable">'+head()+'<tbody>'+Object.entries(groups).map(([year,items])=>{const sums=Object.fromEntries(columns.map(([k])=>[k,reportTotal(items,k,true)]));const open=!collapsedYears.has(year);return '<tr class="yearrow"><td><button class="yearbutton" data-year="'+year+'" aria-expanded="'+open+'" aria-label="Monate für '+year+' '+(open?'zuklappen':'aufklappen')+'"><span class="chevron" aria-hidden="true">›</span>'+year+' '+yearCoverage(items,sums)+'</button></td><td class="yearblank">—</td><td class="yearblank">—</td>'+cells(sums)+'</tr>'+(open?items.map(r=>{const i=reportRowId(r);return '<tr class="month '+(i===currentIndex?'currentrow':'')+'"><td><button class="monthbutton" data-month="'+i+'" aria-expanded="'+expanded.has(i)+'" aria-controls="detail-'+i+'"><span class="chevron" aria-hidden="true">›</span>'+label(r.month).split(' ')[0]+(i===currentIndex?' <span class="tag">Aktuell</span>':'')+'</button></td><td class="bar">'+money(balance(r))+'</td><td>'+status(r)+'</td>'+cells(rowData(r))+'</tr><tr class="detail" id="detail-'+i+'" '+(expanded.has(i)?'':'hidden')+'><td colspan="9"></td></tr>'}).join(''):'');}).join('')+summaryTable(rows,'Gewählter Zeitraum')+'</tbody></table></div>';
document.querySelectorAll('[data-month]').forEach(btn=>{const i=reportRowKey(btn.dataset.month),detail=document.getElementById('detail-'+i);if(expanded.has(i))detail.querySelector('td').innerHTML=details(reportRow(i));btn.onclick=()=>{if(expanded.has(i))expanded.delete(i);else expanded.add(i);btn.setAttribute('aria-expanded',expanded.has(i));detail.hidden=!expanded.has(i);if(expanded.has(i))detail.querySelector('td').innerHTML=details(reportRow(i))}});document.querySelectorAll('[data-year]').forEach(btn=>btn.onclick=()=>{if(collapsedYears.has(btn.dataset.year))collapsedYears.delete(btn.dataset.year);else collapsedYears.add(btn.dataset.year);render()});document.getElementById('totals').innerHTML=''}

function expandAll(open){const rows=reportRows();if(!open)expanded.clear();for(const r of rows){const year=r.month.slice(0,4),i=reportRowId(r);if(open){collapsedYears.delete(year);expanded.add(i)}else collapsedYears.add(year)}render();}
document.getElementById('openAll').onclick=()=>expandAll(true);document.getElementById('closeAll').onclick=()=>expandAll(false);document.getElementById('compareSoll').onchange=e=>{compareSoll=e.target.checked;draw(reportRows());document.getElementById('sollLegend').hidden=!compareSoll;};
function changeRange(){document.querySelectorAll('[data-preset]').forEach(b=>b.setAttribute('aria-pressed','false'));render()}
for (const toggle of personToggles) toggle.onclick=()=>{
 const person=toggle.dataset.barPerson;
 if (visiblePeople.has(person)) visiblePeople.delete(person); else visiblePeople.add(person);
 toggle.setAttribute('aria-pressed',String(visiblePeople.has(person)));
 draw(reportRows());
};
past.onchange=changeRange;future.onchange=changeRange;if(mode)mode.onchange=render;
window.addEventListener('resize',()=>{
 const width=document.getElementById('chart').clientWidth;
 if(width && width!==chartWidth)draw(reportRows());
});render();
