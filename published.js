/* One transport row and pagination renderer for the editor and public output. */
(function(root){'use strict';
 const text=(tag,cls,value)=>{const node=document.createElement(tag);node.className=cls;node.textContent=String(value??'—');return node;};
 const tidy=value=>String(value||'—').replace(/,\s*/g,', ').replace(/žel\.\s*st\./gi,'žel. st.').replace(/\s+/g,' ').trim();
 const paths={
  bus:'M5 17V6a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2ZM5 11h14M8 15h.01M16 15h.01M8 19v2M16 19v2',
  tram:'M5 17V7a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v10a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2ZM5 11h14M8 15h.01M16 15h.01M8 19l-2 2M16 19l2 2M9 2h6',
  train:'M5 16V6a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3ZM5 11h14M8 15h.01M16 15h.01M8 19l-2 3M16 19l2 3',
  metro:'M5 16V6a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3ZM5 11h14M8 15h.01M16 15h.01M8 19l-2 3M16 19l2 3',
  ferry:'M3 17l3 3 6-2 6 2 3-3-3-7H6l-3 7ZM12 3v7M8 6h8M2 22c2-1 4-1 6 0 2-1 4-1 6 0 2-1 4-1 6 0',
  funicular:'M5 17 7 8h10l2 9-2 2H7l-2-2ZM7 13h10M8 19l-2 3M16 19l2 3M12 8V2',
  other:'M12 3v18M3 12h18'
 };
 function badge(row){
  const line=String(row.line||'—').trim(),type=Number(row.route_type),node=document.createElement('span');node.className='route';
  let kind='other',label='spoj';
  if(type===1){kind='metro';label='metro';node.classList.add(['A','B','C'].includes(line.toUpperCase())?'metro-'+line.toLowerCase():'unknown');}
  else if(type===0||type===900){kind='tram';label='tramvaj';node.classList.add('tram');}
  else if(type===2||type>=100&&type<200){kind='train';label='vlak';node.classList.add('train');}
  else if(type===11){kind='bus';label='trolejbus';node.classList.add('trolleybus');}
  else if(type===3||type>=700&&type<800){kind='bus';label='autobus';}
  else if(type===4||type>=1000&&type<1100){kind='ferry';label='přívoz';node.classList.add('ferry');}
  else if(type===7||type>=1300&&type<1400){kind='funicular';label='lanovka';node.classList.add('funicular');}
  else node.classList.add('unknown');
  node.style.setProperty('--route-number-scale',String(Math.min(1,4.2/Math.max(1,[...line].length))));
  const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('width','20');icon.setAttribute('height','20');icon.setAttribute('fill','none');icon.setAttribute('stroke','currentColor');icon.setAttribute('stroke-width','1.8');icon.setAttribute('stroke-linecap','round');icon.setAttribute('stroke-linejoin','round');icon.setAttribute('aria-hidden','true');icon.classList.add('route-icon');
  const path=document.createElementNS('http://www.w3.org/2000/svg','path');path.setAttribute('d',paths[kind]);icon.append(path);
  node.append(icon,text('span','route-number',line));node.setAttribute('aria-label',label+' '+line);node.title=label+' '+line;return node;
 }
 function row(row,{stops,realtime,timeFormat}){
  const node=document.createElement('div');node.className='departure';
  const scheduled=Date.parse(row.scheduled_at),predicted=Date.parse(row.predicted_at),shift=realtime.delaySeconds(row);
  const changed=!row.is_canceled&&row.realtime_available&&Number.isFinite(predicted)&&Number.isFinite(shift)&&Math.abs(shift)>=60;
  const timeCell=text('span','time',timeFormat.format(new Date(changed?predicted:scheduled)));
  if(changed){node.classList.add('has-time-change');timeCell.classList.add(shift>0?'is-delayed':'is-early');timeCell.append(text('small','time-shift',realtime.label(row)));}
  if(row.is_canceled){node.classList.add('is-canceled');timeCell.append(text('small','time-shift','Odřeknuto'));}
  node.append(timeCell,badge(row),text('span','destination',tidy(row.destination)));
  if(stops.length!==1)node.append(text('span','stop',tidy(row.stop_name)));
  const countdown=text('span','countdown','—');if(!row.is_canceled)countdown.dataset.departure=String(Date.parse(realtime.actual(row)));
  node.append(countdown);return node;
 }
 function paginate(items,createRow,viewport,container,automatic=false){
  if(!viewport.clientHeight)return null;
  const measured=items.map(item=>{const node=createRow(item);container.append(node);return {item,node};}),available=viewport.clientHeight;
  const result=[];let current=[],used=0;
  for(const {item,node} of measured){const style=getComputedStyle(node),height=node.offsetHeight+parseFloat(style.marginBottom||0);if(current.length&&used+height>available+.5){result.push(current);current=[];used=0;}current.push(item);used+=height;}
  container.replaceChildren();if(current.length)result.push(current);
  const pages=result.length?result:[[]];
  return automatic?pages.slice(0,1):pages;
 }
 function firstInterval(callback,ms,key){
  if(root.EduvizePageTiming?.firstInterval)return root.EduvizePageTiming.firstInterval(callback,ms,key);
  const timer=root.setInterval(callback,ms);return()=>root.clearInterval(timer);
 }
 const checkedFormat=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',day:'numeric',month:'numeric',hour:'2-digit',minute:'2-digit'});
 function footer({message,shortMessage='Plánované odjezdy, živé údaje označeny',kind='',checked,source='cz_gtfs'}){
  const get=id=>document.getElementById(id),dot=get('dot'),credit=get('footer-caption');
  get('status').textContent=message;
  get('status-short').textContent=shortMessage;
  dot.className='dot '+kind;
  const date=checked==null?new Date(NaN):checked instanceof Date?checked:new Date(checked);
  const valid=Number.isFinite(date.getTime());
  get('updated').textContent=valid?(source==='cz_gtfs'?'Zdroje ČR ověřeny: ':'Data PID: ')+checkedFormat.format(date):'Čas ověření není dostupný';
  get('updated-short').textContent=valid?'Ověřeno: '+checkedFormat.format(date):'Ověření není dostupné';
  if(source==='cz_gtfs'){
   const link=document.createElement('a');link.href='https://portal.cisjr.cz/pub/netex/';link.textContent='Jízdní řády ČR · CIS JŘ · Ministerstvo dopravy';credit.replaceChildren(link);
  }else credit.textContent='Živá data PID · Golemio';
 }
 function compactFooter(width,height,mode='nsp',interactive=true){
  const node=document.querySelector('.footer');
  if(!node)return;
  const short=Math.min(width,height),long=Math.max(width,height);
  node.hidden=mode==='nsp'&&!interactive&&(width<=960&&height<=720||short<=1080&&long/short>=1.9);
  node.dataset.compact=String(width<1800||height<800);
 }
 async function nationalCheckedAt(){
  try{
   const base='/eduvize-jizdni-rady/data/';
   const [checkResponse,manifestResponse]=await Promise.all([fetch(base+'national-check.json',{cache:'no-store'}),fetch(base+'national/manifest.json',{cache:'no-store'})]);
   if(!checkResponse.ok||!manifestResponse.ok)return null;
   const [check,manifest]=await Promise.all([checkResponse.json(),manifestResponse.json()]);
   const timestamp=Date.parse(check.checked_at||'');
   return check.schemaVersion===1&&check.generation_id===manifest.generation_id&&Number.isFinite(timestamp)&&timestamp<=Date.now()+60000?check.checked_at:null;
  }catch{return null;}
 }
 root.EduvizeTransportView=Object.freeze({row,paginate,firstInterval,footer,compactFooter,nationalCheckedAt});
})(window);
/* Public transport output uses the same view as the editor and only scoped published data. */
(function(root){'use strict';
 const $=id=>document.getElementById(id),stage=$('stage');
 const time=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',hour:'2-digit',minute:'2-digit'});
 const date=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',weekday:'long',day:'numeric',month:'long',year:'numeric'});
 const outputId=new URL(location.href).searchParams.get('edu-output');
 if(!outputId||!stage)return;
 let snapshot,metrics,rows=[],pageGroups=[[]],plannedStops=new Set(),page=0,poll=null,paging=null,abort=null,stopped=false,generation=0;
 let contentReady=false,pager;
 function ensureContent(){
  if(contentReady)return;
  stage.replaceChildren($('transport-content').content.cloneNode(true));
  root.EduvizeAppIcons.mount(stage.querySelector('[data-edu-app-icon]'),'transport');
  pager=$('transportPager');
  stage.querySelector('.footer').append(pager);
  contentReady=true;
  pager.querySelector('#previous').onclick=()=>{page=Math.max(0,page-1);renderRows()};
  pager.querySelector('#next').onclick=()=>{page=Math.min(pageGroups.length-1,page+1);renderRows()};
  new ResizeObserver(scheduleRows).observe($('viewport'));
  clock();
 }
 function showError(message){
  if(!contentReady){const node=document.createElement('p');node.className='message';node.setAttribute('role','status');node.textContent=message;stage.replaceChildren(node);return;}
  root.EduvizeTransportView.footer({message,shortMessage:message,kind:'error',source:snapshot?.payload?.source});
 }
 const text=(className,value)=>{const node=document.createElement('span');node.className=className;node.textContent=String(value??'—');return node;};
 const tidy=value=>String(value||'—').replace(/,\s*/g,', ').replace(/žel\.\s*st\./gi,'žel. st.').replace(/\s+/g,' ').trim();
 function updateHeader(){if(!snapshot)return;const visible=pageGroups[page]||[],limit=snapshot.payload.limit,windowMinutes=limit===0?root.EduvizeTransportLayout.visibleWindowMinutes(visible,row=>row.predicted_at||row.scheduled_at,720):snapshot.payload.minutes;root.EduvizeTransportLayout.setHeader($('station'),snapshot.payload.stops.map(tidy),windowMinutes);}
 let headerFitFrame=0,rowsFrame=0;
 function fitHeader(){for(const node of stage.querySelectorAll('.head .edu-header-title,.head .edu-header-meta')){node.style.removeProperty('font-size');let size=parseFloat(getComputedStyle(node).fontSize);for(let attempt=0;attempt<12&&node.clientWidth&&node.scrollWidth>node.clientWidth+1;attempt++){size*=node.clientWidth/node.scrollWidth;node.style.setProperty('font-size',Math.max(1,size-.2)+'px','important');}}}
 function scheduleHeaderFit(){cancelAnimationFrame(headerFitFrame);headerFitFrame=requestAnimationFrame(fitHeader);}
 function scheduleRows(){cancelAnimationFrame(rowsFrame);rowsFrame=requestAnimationFrame(()=>{if(contentReady&&snapshot&&!stopped)renderRows();});}
 function clock(){const now=new Date();$('clock').textContent=time.format(now);$('date').textContent=date.format(now);for(const node of document.querySelectorAll('[data-departure]')){const remaining=Number(node.dataset.departure)-Date.now();node.textContent=remaining<=0?'Odjíždí':Math.ceil(remaining/60000)+' min';}updateHeader();scheduleHeaderFit();}
 function stop(){generation++;clearTimeout(poll);paging?.();abort?.abort();abort=null;poll=null;paging=null;}
 function clear(error){stopped=true;stop();rows=[];const message=error?.status===410?'Výstup byl odvolán.':'Výstup není dostupný.';if(contentReady){$('rows').replaceChildren();$('station').textContent='';pager.hidden=true;}showError(message);}
 function size(p,m){
  const g=m.geometry,fixed=p.mode!=='web',w=g.width,h=g.height;
  document.documentElement.dataset.outputMode=p.mode;
  if(document.documentElement.dataset.kioskStyleOne!=='true')document.documentElement.dataset.kioskHeader=p.mode==='kiosk'&&p.kioskLayout==='menu'?'light':'dark';
  document.documentElement.classList.toggle('kiosk-output',p.mode==='kiosk');
  document.documentElement.classList.toggle('web-output',!fixed);
  document.body.classList.toggle('web-mode',!fixed);
  stage.dataset.compact=String(fixed&&(g.ratio>=2.7||(w<=1200&&h<=720)));
  root.EduvizeTransportView.compactFooter(w,h,p.mode,p.interaction==='interactive');
  stage.style.width=fixed?w+'px':'100%';stage.style.height=fixed?h+'px':'auto';stage.style.minHeight=fixed?'0':'100vh';
  const scale=fixed?Math.min(innerWidth/w,innerHeight/h):1;
  stage.style.transform=fixed?'scale('+scale+')':'';
  stage.style.marginLeft=fixed?Math.max(0,(innerWidth-w*scale)/2)+'px':'';
  stage.style.marginTop=fixed?Math.max(0,(innerHeight-h*scale)/2)+'px':'';
  for(const name of ['--edu-footer-text-size','--edu-footer-control-size','--edu-footer-control-font','--edu-footer-row-height'])document.documentElement.style.removeProperty(name);
  if(fixed){
   const short=Math.min(w,h),control=Math.max(48,Math.min(76,short*.038));
   document.documentElement.style.setProperty('--edu-footer-text-size',Math.max(18,Math.min(28,short*.015))+'px');
   document.documentElement.style.setProperty('--edu-footer-control-size',control+'px');
   document.documentElement.style.setProperty('--edu-footer-control-font',Math.max(17,Math.min(25,control*.33))+'px');
   document.documentElement.style.setProperty('--edu-footer-row-height',control+16+'px');
  }
  root.EduvizeTransportLayout.apply(stage,{web:!fixed},w,h);
  for(const [key,value] of Object.entries(m.header))stage.style.setProperty('--edu-header-'+key,value+'px');
  const inset=(m.header.height-m.header.icon)/2;stage.style.setProperty('--edu-header-inset',inset+'px');stage.style.setProperty('--edu-header-gap',inset+'px');
  for(const [key,value] of Object.entries(m.text))stage.style.setProperty('--edu-text-'+key,value+'px');
  scheduleHeaderFit();
 }
 function delaySeconds(row){
  if(!row.realtime_available)return null;
  const scheduled=Date.parse(row.scheduled_at),predicted=Date.parse(row.predicted_at);
  if(Number.isFinite(scheduled)&&Number.isFinite(predicted))return Math.round((predicted-scheduled)/60000)*60;
  return Number.isFinite(row.delay_seconds)?row.delay_seconds:null;
 }
 function delayLabel(row){
  if(row.is_canceled)return 'Odřeknuto';
  const seconds=delaySeconds(row);
  if(!Number.isFinite(seconds))return plannedStops.has(row.stop_name)?'':'Bez dat';
  if(Math.abs(seconds)<60)return 'Včas';
  return (seconds>0?'+':'−')+Math.floor(Math.abs(seconds)/60)+' min';
 }
 const publicRealtime=Object.freeze({delaySeconds,actual:row=>row.predicted_at||row.scheduled_at,label:delayLabel});
 function rowNode(row){return root.EduvizeTransportView.row(row,{stops:snapshot.payload.stops,realtime:publicRealtime,timeFormat:time});}
  function paginate(){
  if(snapshot.presentation.mode==='web')return [rows];
  return root.EduvizeTransportView.paginate(rows,rowNode,$('viewport'),$('rows'),snapshot.payload.limit===0);
 }
 function renderRows(){
  if(!snapshot)return;
  const interactive=snapshot.presentation.interaction==='interactive';
  $('rows').replaceChildren();const measuredPages=paginate();if(!measuredPages)return;pageGroups=measuredPages;page=Math.min(page,pageGroups.length-1);
  for(const row of pageGroups[page])$('rows').append(rowNode(row));
  if(!rows.length){const message=document.createElement('div');message.className='message';message.textContent='V nastaveném intervalu nejsou odjezdy.';$('rows').append(message);}
  clock();
  pager.hidden=pageGroups.length<2||!interactive;
  $('pagination').textContent=!interactive&&pageGroups.length>1?(page+1)+'/'+pageGroups.length:'';
  pager.querySelector('#page').textContent=(page+1)+'/'+pageGroups.length;
  pager.querySelector('#previous').disabled=page===0;
  pager.querySelector('#next').disabled=page===pageGroups.length-1;
 }
 function pagerUnavailable(){
  const rect=pager.getBoundingClientRect(),bounds=stage.getBoundingClientRect();
  return pager.hidden||!pager.getClientRects().length||getComputedStyle(pager).visibility==='hidden'||rect.bottom>bounds.bottom+1;
 }
 async function tick(token){if(stopped||token!==generation)return;abort=new AbortController();
  try{
   const dataClient=root.EduvizeOutputClient.create({signal:abort.signal}),value=await dataClient.getPublicData(outputId);
   if(token!==generation||stopped)return;
   if(value.schemaVersion!==1||!Array.isArray(value.data?.departures))throw Error('Neplatná dopravní data');
   rows=value.data.departures;plannedStops=new Set(value.data.plannedStops||[]);page=0;ensureContent();size(snapshot.presentation,metrics);renderRows();
   const observation=snapshot.payload.source==='cz_gtfs'?await root.EduvizeTransportView.nationalCheckedAt():value.observedAt,planned=plannedStops.size>0,missing=value.data.missingStops||[];
   if(token!==generation||stopped)return;
   const liveFailure=planned||!value.complete;
   const message=missing.length?'Chybí ověřená data: '+missing.join(', '):liveFailure?'Plánované odjezdy ČR · živé údaje pouze u označených spojů':value.stale?'Pozor: jízdní řády nejsou aktuálně obnovené':'Živá data PID · Golemio';
   root.EduvizeTransportView.footer({message,shortMessage:missing.length||value.stale?message:undefined,kind:liveFailure||value.stale||missing.length?'error':'',checked:observation,source:snapshot.payload.source});

  }catch(error){if(token!==generation||stopped)return;if([403,404,410].includes(error.status)){clear(error);return;}rows=[];if(contentReady)$('rows').replaceChildren();showError('Odjezdy dočasně nejsou dostupné.');}
  if(token===generation&&!stopped)poll=setTimeout(()=>tick(token),30000);
 }
 function resume(){if(stopped||poll!==null||abort)return;tick(generation);}
 root.addEventListener('resize',()=>{if(snapshot){size(snapshot.presentation,metrics);if(contentReady)renderRows()}});
 setInterval(()=>{if(contentReady)clock()},10000);document.fonts?.ready.then(()=>{scheduleHeaderFit();scheduleRows();});
 root.EduvizeOutputRuntime.start({appId:'transport',outputId,
  onPresentation:(presentation,m)=>size(presentation,m),
  render:(value,m,{signal})=>{stop();stopped=false;snapshot=value;metrics=m;rows=[];page=0;document.documentElement.dataset.transportSingleStop=String(value.payload.stops.length===1);size(value.presentation,m);signal.addEventListener('abort',stop,{once:true});},
  onReady:()=>{resume();if(!paging)paging=root.EduvizeTransportView.firstInterval(()=>{if(pageGroups.length>1&&(snapshot.presentation.interaction==='display'||pagerUnavailable())){page=(page+1)%pageGroups.length;renderRows()}},snapshot.payload.pageSeconds*1000,stage)},
  onError:()=>{stop();showError('Ověření publikace dočasně není dostupné.');},clear});
})(window);
