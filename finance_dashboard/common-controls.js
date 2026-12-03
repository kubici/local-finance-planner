let activeView='large';
function updatePeriodCaption(){
 const dashboard=!document.getElementById('dashboardView').hidden;
 if(dashboard){
  const rows=reportRows();
  document.getElementById('periodCaption').textContent=label(rows[0].month)+' – '+label(rows.at(-1).month);
  return;
 }
 const period=selectedPeriod();document.getElementById('periodCaption').textContent=label(period.start)+' – '+label(period.end)+' · Aktueller Monat immer enthalten';}
function refreshPeriod(){changeRange();renderLarge();renderTransfers();updatePeriodCaption();}
function applyPeriodPreset(preset){const anchor=document.getElementById('dashboardView').hidden?today:all[currentIndex].month;const month=Number(anchor.slice(5,7));syncPastOptions(preset==='year'?month-1:0);future.value=preset==='year'?String(12-month):preset;refreshPeriod();document.querySelectorAll('[data-preset]').forEach(button=>button.setAttribute('aria-pressed',button.dataset.preset===preset));}
function showFinanceView(view){activeView=view;for(const name of ['dashboard','fixed','large','transfers']){document.getElementById(name+'View').hidden=name!==view;document.getElementById(name+'Controls').hidden=name!==view;}document.getElementById('periodControls').hidden=view==='fixed';document.getElementById('fixedPeriodHint').hidden=view!=='fixed';document.getElementById('fixedFilter').open=false;document.getElementById('largeFilter').open=false;document.querySelectorAll('[data-view]').forEach(button=>button.setAttribute('aria-pressed',button.dataset.view===view));if(view==='dashboard')render();else{syncPastOptions();updatePeriodCaption();if(view==='fixed')renderFixed();else if(view==='large')renderLarge();else renderTransfers();}}
past.onchange=refreshPeriod;future.onchange=refreshPeriod;
document.querySelectorAll('[data-preset]').forEach(button=>button.onclick=()=>applyPeriodPreset(button.dataset.preset));
document.querySelectorAll('[data-view]').forEach(button=>button.onclick=()=>showFinanceView(button.dataset.view));
document.querySelectorAll('[data-scope]').forEach(button=>button.onclick=()=>{scope=button.dataset.scope;render();renderFixed();renderLarge();renderTransfers();});
applyPeriodPreset('year');showFinanceView(activeView);

if(mode)window.addEventListener('message',event=>{if(event.source!==window.parent||event.data?.type!=='finance-data-source'||!['engine','previous','numbers'].includes(event.data.value)||!Array.from(mode.options).some(o=>o.value===event.data.value))return;mode.value=event.data.value;render();});

// Report content height so narrow embedded planners share the page scroll.
if(window.parent!==window&&typeof ResizeObserver!=='undefined'){
 let lastHeight=0,resizePending=false;
 const reportHeight=()=>{resizePending=false;const height=Math.ceil(root.getBoundingClientRect().height);if(height>0&&height!==lastHeight){lastHeight=height;window.parent.postMessage({type:'finance-content-height',height},'*');}};
 const scheduleHeight=()=>{if(!resizePending){resizePending=true;requestAnimationFrame(reportHeight);}};
 new ResizeObserver(scheduleHeight).observe(root);window.addEventListener('load',scheduleHeight);scheduleHeight();
}
