/* Bootstrap CSS components, native app behavior. No dependency, fetch or storage. */
(() => {
 'use strict';
 if(!document.documentElement||!document.documentElement.classList)return;
 function apply(root){
  const add=(selector,classes)=>root.querySelectorAll(selector).forEach(el=>el.classList.add(...classes.split(' ')));
  add('button','btn');
  root.querySelectorAll('button').forEach(el=>{
   if(el.matches('.monthbutton,.fixedbutton,.categorybutton,.yearbutton'))el.classList.add('btn-link');
   else if(!el.classList.contains('btn-primary')&&!el.classList.contains('btn-outline-primary'))el.classList.add('btn-outline-primary');
  });
  add('select','form-select');add('input[type="checkbox"]','form-check-input');add('input[type="range"]','form-range');
  root.querySelectorAll('input[type="checkbox"]').forEach(el=>{
   if(el.matches('[data-group],[data-scenario]')){el.setAttribute('role','switch');el.parentElement.classList.add('form-switch');}
  });
  add('.panel,.card,.metric,.workspacecontrols,aside','card');
  add('table','table table-hover');add('.tablewrap','table-responsive');
  add('.tag,.badge,.fixedstatus','badge');
  add('.notice,.migrationnotice,.warning','alert alert-secondary');
  add('.tabs,.viewtabs,#planModes','nav nav-pills');
  root.querySelectorAll('.nav button').forEach(el=>el.classList.add('nav-link'));
  root.querySelectorAll('.tablewrap').forEach(el=>{if(!el.hasAttribute('tabindex')){el.tabIndex=0;el.setAttribute('role','region');el.setAttribute('aria-label','Financial values · scroll horizontally');}});
 }
 function boot(){
  const root=document.getElementById('finance-period-controls')||document.body;
  root.classList.add('fp-ui');document.documentElement.classList.add('fp-page');
  const media=window.matchMedia('(prefers-color-scheme:dark)');
  const sync=()=>document.documentElement.setAttribute('data-bs-theme',media.matches?'dark':'light');
  sync();if(media.addEventListener)media.addEventListener('change',sync);
  apply(root);
  let pending=false;
  new MutationObserver(()=>{if(pending)return;pending=true;queueMicrotask(()=>{pending=false;apply(root);});}).observe(root,{childList:true,subtree:true});
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot,{once:true});else boot();
})();
