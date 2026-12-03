(()=>{
 if(window.financePrivacy)return;
 let active=false,pending=false,svgId=0;const saved=new Map(),money=/\d[\d.,\s\u00a0]*(?:€|EUR)|€\s*[-+−]?\d/i;
 const button=document.createElement('button');button.type='button';button.id='financePrivacyToggle';button.className='financePrivacyToggle';
 const eye='<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',slash='<path d="m3 3 18 18"/>';
 function children(){for(const f of document.querySelectorAll('iframe'))f.contentWindow?.postMessage({type:'finance-privacy',active},'*');}
 function decorate(){
  pending=false;observer.disconnect();
  const walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT),nodes=[];while(walk.nextNode())nodes.push(walk.currentNode);
  for(const n of nodes){const p=n.parentElement;if(!p||p.closest('script,style,textarea,select,.finance-private,#financePrivacyToggle,title')||!money.test(n.textContent))continue;
   if(p.namespaceURI==='http://www.w3.org/2000/svg')p.classList.add('finance-private');else{const s=document.createElement('span');s.className='finance-private';n.replaceWith(s);s.append(n);}
  }
  // Native SVG filters also cover chart text in browsers that do not render
  // CSS blur consistently on SVG text. Keep the curve and time axis sharp.
  for(const svg of document.querySelectorAll('svg'))if(svg.querySelector('.finance-private')&&!svg.querySelector('[data-finance-privacy-filter]')){
   const ns='http://www.w3.org/2000/svg',defs=document.createElementNS(ns,'defs'),filter=document.createElementNS(ns,'filter'),blur=document.createElementNS(ns,'feGaussianBlur'),id='finance-privacy-blur-'+(++svgId);
   filter.id=id;filter.setAttribute('data-finance-privacy-filter','');filter.setAttribute('x','-100%');filter.setAttribute('y','-100%');filter.setAttribute('width','300%');filter.setAttribute('height','300%');blur.setAttribute('stdDeviation','7');filter.append(blur);defs.append(filter);svg.prepend(defs);svg.style.setProperty('--finance-private-svg-filter','url("#'+id+'")');
  }
  if(active){for(const e of document.querySelectorAll('[title],[aria-label],[aria-valuetext],svg title'))for(const key of ['title','aria-label','aria-valuetext',...(e.localName==='title'?['textContent']:[])]){const value=key==='textContent'?e.textContent:e.getAttribute(key);if(value&&money.test(value)){let m=saved.get(e);if(!m){m={};saved.set(e,m);}m[key]=value;if(key==='textContent')e.textContent='Betrag verborgen';else e.setAttribute(key,'Betrag verborgen');}}}
  else{for(const [e,attrs] of saved)for(const [k,v] of Object.entries(attrs)){if(k==='textContent')e.textContent=v;else e.setAttribute(k,v);}saved.clear();}
  document.querySelectorAll('.finance-private').forEach(e=>{if(active)e.setAttribute('aria-hidden','true');else e.removeAttribute('aria-hidden');});
  observer.observe(document.body,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['title','aria-label','aria-valuetext']});
 }
 const observer=new MutationObserver(()=>{if(!pending){pending=true;queueMicrotask(decorate);}});
 function set(value,broadcast=true){active=!!value;document.documentElement.classList.toggle('finance-privacy',active);button.setAttribute('aria-pressed',String(active));button.setAttribute('aria-label',active?'Beträge anzeigen':'Beträge verbergen');button.innerHTML=eye+(active?slash:'')+'</svg>';decorate();children();if(broadcast&&window.parent!==window)window.parent.postMessage({type:'finance-privacy-request',active},'*');}
 button.addEventListener('click',()=>set(!active));
 const header=document.querySelector('header.top');if(header){const group=document.createElement('div');group.className='financePrivacyActions';const source=header.querySelector(':scope > .headerSource,:scope > .datasource');if(source)group.append(source);group.append(button);header.append(group);}
 window.addEventListener('message',e=>{if(e.source===window.parent&&e.data?.type==='finance-privacy'&&typeof e.data.active==='boolean')set(e.data.active,false);else if([...document.querySelectorAll('iframe')].some(f=>f.contentWindow===e.source)){if(e.data?.type==='finance-privacy-request'&&typeof e.data.active==='boolean')set(e.data.active);else if(e.data?.type==='finance-privacy-ready')children();}});
 document.querySelectorAll('iframe').forEach(f=>f.addEventListener('load',children));
 window.financePrivacy={set,get active(){return active;}};set(false,false);if(window.parent!==window)window.parent.postMessage({type:'finance-privacy-ready'},'*');
})();
