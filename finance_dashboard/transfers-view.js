const TRANSFER_DATA=JSON.parse(ui.getElementById('candidate-scenarios').textContent).transfers;
const collapsedTransferYears=new Set();
function renderTransfers(){
 if(!TRANSFER_DATA)return;
 const t=TRANSFER_DATA,selected=[...ui.querySelectorAll('[data-scenario]')].filter(x=>x.checked).map(x=>x.dataset.scenario).sort().join('|')||'Basis';
 const variant=t.variants[selected],source=typeof variant==='string'?t.variants[variant]:variant,period=selectedPeriod();
 const rows=source.filter(r=>r[0]>=period.start&&r[0]<=period.end),people=['person_a','person_b','household'];
 const accounts=t.accounts,byMonth=new Map(source.map(r=>[r[0],r]));
 const cellClass=(person,index,change='')=>{const classes=[...(index===0?['account-start']:[]),...(person==='household'?['account-total']:[]),...(change?[change]:[])];return classes.length?' class="'+classes.join(' ')+'"':'';};
 const sumRows=items=>accounts.map((a,i)=>Object.fromEntries(people.map(p=>[p,items.some(r=>!r[1][i]||r[1][i][p]===null)?null:(items.reduce((n,r)=>n+Math.round(Number(r[1][i][p])*100),0)/100).toFixed(2)])));
 const summaryCells=values=>values.map(a=>people.map((p,j)=>'<td'+cellClass(p,j)+'>'+(a[p]===null?'—':money(a[p]))+'</td>').join('')).join('');
 const monthCells=r=>{const previous=byMonth.get(calendarMonthOffset(r[0],-1));return r[1].map((a,i)=>people.map((p,j)=>{const value=a?.[p],before=previous?.[1][i]?.[p],known=value!==null&&value!==undefined&&before!==null&&before!==undefined;const delta=known?Math.round(Number(value)*100)-Math.round(Number(before)*100):0,change=delta>0?'transfer-up':delta<0?'transfer-down':'';return '<td'+cellClass(p,j,change)+(change?' title="'+(delta>0?'Erhöhung':'Senkung')+' gegenüber dem Vormonat um '+esc(money(Math.abs(delta)/100))+'"':'')+'>'+(change?'<span aria-hidden="true">'+(delta>0?'↑':'↓')+'</span> ':'')+(value===null||value===undefined?'—':money(value))+'</td>';}).join('')).join('');};
 ui.getElementById('transferHead').innerHTML='<tr><th rowspan="2">Monat</th>'+accounts.map(a=>'<th class="account-start" colspan="'+people.length+'">'+esc(a.name)+'</th>').join('')+'</tr><tr>'+accounts.map(()=>people.map((p,j)=>'<th'+cellClass(p,j)+'>'+({person_a:'Person A',person_b:'Person B',household:'Gesamt'}[p])+'</th>').join('')).join('')+'</tr>';
 const groups={};rows.forEach(r=>(groups[r[0].slice(0,4)]??=[]).push(r));
 ui.getElementById('transferRows').innerHTML=Object.entries(groups).map(([year,items])=>{const open=!collapsedTransferYears.has(year);return '<tr class="yearrow"><th scope="row"><button class="yearbutton" data-transfer-year="'+year+'" aria-expanded="'+open+'" aria-label="Monate für '+year+' '+(open?'zuklappen':'aufklappen')+'"><span class="chevron" aria-hidden="true">›</span>'+year+'</button></th>'+summaryCells(sumRows(items))+'</tr>'+(open?items.map(r=>'<tr class="transfer-month '+(r[0]===today?'currentrow':'')+'"><th scope="row">'+label(r[0])+(r[0]===today?' <span class="tag">Aktuell</span>':'')+'</th>'+monthCells(r)+'</tr>').join(''):'');}).join('');
 ui.querySelectorAll('[data-transfer-year]').forEach(button=>button.onclick=()=>{const year=button.dataset.transferYear;collapsedTransferYears.has(year)?collapsedTransferYears.delete(year):collapsedTransferYears.add(year);renderTransfers();});
 ui.getElementById('transferTotals').innerHTML='<tr class="total"><th>Zeitraum gesamt</th>'+summaryCells(sumRows(rows))+'</tr>';
 ui.getElementById('transferCaption').textContent='Gemeinsame Überweisungen · Person A & Person B'+' · '+label(period.start)+' – '+label(period.end)+' · '+(selected==='Basis'?'Basisplanung':'Basis + '+selected.split('|').join(' + '));
}
ui.getElementById('transferCloseAll').onclick=()=>{TRANSFER_DATA?.variants.Basis.forEach(r=>collapsedTransferYears.add(r[0].slice(0,4)));renderTransfers();};
ui.getElementById('transferOpenAll').onclick=()=>{collapsedTransferYears.clear();renderTransfers();};
