'use strict';
(()=>{
const $=id=>document.getElementById(id);
const fmt=f=>(f/1e6).toFixed(6).replace(/0{1,3}$/,'');
const modes=['NFM','IQ','AIS','DSC','ASM','AIS_AMRD','NFM_OR_LR_AIS','REGIONAL_DATA_OR_NFM','VDES_OR_NFM'];
let groups=[],draft=[],library={},active=null,confirmed=null,revision=0,status=null,busy=false;
const txt=(id,v)=>$(id).textContent=v,fail=e=>txt('notice',String(e.message||e));
const cell=(tr,v)=>{const td=tr.insertCell();td.textContent=v??'';return td};
function ctl(parent,label,fn,disabled=false){const b=document.createElement('button');b.type='button';b.textContent=label;b.disabled=disabled;b.onclick=fn;parent.append(b);return b}
function hz(v,unit=1000000){const t=String(v).trim().replace(',','.'); if(!/^\d+(?:\.\d{1,6})?$/.test(t))throw Error('Введите точное число');const [whole,fraction='']=t.split('.');const denom=10**fraction.length;const f=Number(whole)*unit+Number(fraction||0)*unit/denom;if(!Number.isSafeInteger(f)||f<=0)throw Error('Некорректная частота / шаг');return f}
async function request(path,data){
 const r=await fetch(path,data===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json','X-PMW-Admin':'1'},body:JSON.stringify(data)});
 const b=await r.json();if(!r.ok)throw Error(b.error||'HTTP '+r.status);return b;
}
function buttons(){
 const blocked=busy||!status||status.stale||status.cleanup_pending||status.action?.state==='running'||['preparing','recording','unknown'].includes(status.capture?.state);
 $('apply').disabled=!confirmed?.activation_allowed||blocked;
 $('savePlan').disabled=!confirmed||busy||!$('name').value.trim();
 $('export').disabled=!confirmed;
 $('ais').disabled=!confirmed?.preview.routes.some(r=>r.kind==='digital'&&[161975000,162025000].includes(r.frequency_hz));
 if($('ais').disabled)$('ais').checked=false;
}
function invalidate(){
 revision++;confirmed=null;txt('analysis','Черновик изменён; требуется повторная проверка.');buttons()
}
function drawDraft(){
 const b=$('draft');b.replaceChildren();txt('count',draft.length+' / 30');
 draft.forEach((c,i)=>{
  const tr=b.insertRow(),rank=cell(tr,i+1);
  ctl(rank,'↑',()=>{[draft[i-1],draft[i]]=[draft[i],draft[i-1]];drawDraft();invalidate()},i===0);
  ctl(rank,'↓',()=>{[draft[i+1],draft[i]]=[draft[i],draft[i+1]];drawDraft();invalidate()},i===draft.length-1);
  const label=document.createElement('input');label.className='label';label.value=c.channel;label.maxLength=64;
  label.setAttribute('aria-label','Имя канала '+(i+1));label.oninput=()=>{c.channel=label.value;invalidate()};cell(tr,'').append(label);
  const freq=document.createElement('input');freq.inputMode='decimal';freq.value=c.frequency_hz===null?c.frequencyText:fmt(c.frequency_hz);
  freq.setAttribute('aria-label','Частота '+(i+1));freq.onchange=()=>{try{c.frequency_hz=hz(freq.value);c.frequencyText=null;invalidate();drawCatalog()}catch(e){c.frequency_hz=null;c.frequencyText=freq.value;invalidate();fail(e)}};freq.oninput=()=>{try{c.frequency_hz=hz(freq.value);c.frequencyText=null}catch{c.frequency_hz=null;c.frequencyText=freq.value}invalidate()};
  cell(tr,'').append(freq);
  const mode=document.createElement('select');for(const m of modes)mode.add(new Option(m,m));mode.value=c.mode;mode.setAttribute('aria-label','Вид тракта '+(i+1));mode.onchange=()=>{c.mode=mode.value;invalidate()};cell(tr,'').append(mode);
  ctl(cell(tr,''),'Удалить',()=>{draft.splice(i,1);drawDraft();drawCatalog();invalidate()});
 });
}
function group(){return groups.find(g=>g.id===$('group').value)}
function copyRows(rows){return rows.map(({channel,frequency_hz,mode})=>({channel,frequency_hz,mode}))}
function append(rows){
 try{
 const clean=copyRows(rows),have=new Set(draft.map(x=>x.frequency_hz));
 for(const r of clean){if(have.has(r.frequency_hz))throw Error('Частота уже в черновике: '+fmt(r.frequency_hz));have.add(r.frequency_hz)}
 if(draft.length+clean.length>30)throw Error('Лимит 30 физических частот');
 draft.push(...clean);drawDraft();drawCatalog();invalidate();txt('notice','Добавлено: '+clean.length);
 }catch(e){fail(e)}
}
function drawCatalog(){
 const b=$('catalog');b.replaceChildren();const g=group();if(!g)return;
 const q=$('filter').value.toLowerCase().trim().replace(',','.');
 const used=new Set(draft.map(c=>c.frequency_hz));
 for(const r of g.channels){if(q&&!(r.channel+' '+fmt(r.frequency_hz)+' '+(r.note||'')).toLowerCase().includes(q))continue;
  const tr=b.insertRow(),pick=cell(tr,'');
  ctl(pick,'+',()=>append([r]),used.has(r.frequency_hz)||draft.length>=30);
  if(r.pair){const pair=g.channels.filter(x=>x.pair===r.pair);if(pair.length===2)ctl(pick,'Пара',()=>append(pair),draft.length>28||pair.some(x=>used.has(x.frequency_hz)))}
  cell(tr,r.channel);cell(tr,fmt(r.frequency_hz));cell(tr,r.mode);cell(tr,[r.pair,r.note].filter(Boolean).join(' · '));
 }
}
$('filter').oninput=drawCatalog;
$('group').onchange=()=>{
 const g=group();$('preset').replaceChildren();g.presets.forEach((p,i)=>$('preset').add(new Option(p.name,String(i))));txt('source',g.source);drawCatalog();
};
function setDraft(plan){
 if(!Array.isArray(plan.channels)||plan.channels.length>30)throw Error('Ожидается список до 30 каналов');
 draft=copyRows(plan.channels);
 $('lo').value=plan.lo_hz?fmt(plan.lo_hz):'';
 $('extended').checked=plan.allow_extended_tuning===true;
 drawDraft();drawCatalog();invalidate()
}
$('loadPreset').onclick=()=>{try{
 const p=group().presets[Number($('preset').value)];
 setDraft(p);$('name').value=p.name;txt('notice','Готовый план загружен. Проверьте расширенный RF и нажмите «Проверить».')
}catch(e){fail(e)}};
$('clearDraft').onclick=()=>{draft=[];$('lo').value='';drawDraft();drawCatalog();invalidate()};
$('addGrid').onclick=()=>{try{
 const first=hz($('gridStart').value),step=hz($('gridStep').value,1000),end=$('gridEnd').value.trim();
 let n=Number($('gridCount').value);if(end){const delta=hz(end)-first;if(delta<0||delta%step!==0)throw Error('Конец не попадает в сетку');n=delta/step+1;}
 const no=Number($('gridNumber').value),prefix=$('gridLabel').value.trim();const mode=$('gridMode').value;
 if(!Number.isInteger(n)||n<1||n>30||!prefix||!Number.isInteger(no)||no<0||no>99999)throw Error('Некорректная сетка');
 const rows=Array.from({length:n},(_,i)=>({frequency_hz:first+i*step,channel:prefix+(i+no),mode}));
 if(rows.some(r=>!Number.isSafeInteger(r.frequency_hz)))throw Error('Частота вне диапазона');
 append(rows)
}catch(e){fail(e)}};
$('lo').oninput=invalidate;$('extended').onchange=invalidate;$('name').oninput=buttons;
function makeRequest(){
 const req={channels:draft.map(c=>({channel:c.channel,frequency_hz:c.frequency_hz,mode:c.mode})),allow_extended_tuning:$('extended').checked};
 if($('lo').value.trim())req.lo_hz=hz($('lo').value);
 return req
}
$('validate').onclick=async()=>{invalidate();const ticket=revision;try{
 const result=await request('/api/plans/validate',makeRequest());if(ticket!==revision)return;
 confirmed=result;const p=result.preview;
 txt('analysis',p.channels+' / 30 · LO '+fmt(p.lo_hz)+' МГц · голос '+p.voice_channels+' · IQ '+p.digital_channels+' · DMA расчёт '+(p.metrics.dma_bytes_s_ceiling/1e6).toFixed(3)+' MB/s. '+(result.activation_blocker||'Структурно допустим; RF не подтверждён.'));
 txt('notice','План проверен. Не применён.');$('ais').checked=!!status?.receiver?.ais_requested;buttons();
 }catch(e){if(ticket===revision)fail(e)}};
async function refreshLibrary(){
 const r=await request('/api/plans/library');library=r.saved;active=r.active;
 const sel=$('saved'),old=sel.value;sel.replaceChildren();sel.add(new Option('—',''));for(const name of Object.keys(library))sel.add(new Option(name,name));if(Object.hasOwn(library,old))sel.value=old;
}
$('loadSaved').onclick=()=>{try{const n=$('saved').value;if(!Object.hasOwn(library,n))throw Error('Выберите план');setDraft(library[n]);$('name').value=n}catch(e){fail(e)}};
$('loadActive').onclick=()=>{try{
 const p=active||groups.find(g=>g.id==='marine')?.presets[0];
 setDraft(p);if(!active)$('extended').checked=true;$('name').value='Текущий план'
}catch(e){fail(e)}};
$('savePlan').onclick=async()=>{try{if(!confirmed)return;const name=$('name').value.trim();
 if(Object.hasOwn(library,name)&&!confirm('Заменить сохранённый план «'+name+'»?'))return;
 await request('/api/plans/save',{name,request:confirmed.request});await refreshLibrary();$('saved').value=name;txt('notice','Сохранено в RAM.')
}catch(e){fail(e)}};
$('deleteSaved').onclick=async()=>{try{const n=$('saved').value;if(!Object.hasOwn(library,n)||!confirm('Удалить сохранённый план «'+n+'»? Активный план не изменится.'))return;
 await request('/api/plans/delete',{name:n});await refreshLibrary();txt('notice','Удалён сохранённый черновик.')
}catch(e){fail(e)}};
$('export').onclick=()=>{if(!confirmed)return;const a=document.createElement('a'),url=URL.createObjectURL(new Blob([JSON.stringify(confirmed.request,null,2)+'\n'],{type:'application/json'}));a.href=url;a.download='pmw-plan.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
$('import').onchange=async()=>{try{const file=$('import').files[0];if(!file)return;if(file.size>16384)throw Error('Файл слишком большой');const parsed=JSON.parse(await file.text());
 const result=await request('/api/plans/validate',parsed);setDraft(result.request);txt('notice','Импортировано; проверьте черновик и примените явно.')
}catch(e){fail(e)}finally{$('import').value=''}};
$('apply').onclick=async()=>{if(!confirmed?.activation_allowed||busy)return;
 if(!confirm('Перезапустить приёмник и заменить аппаратный план? Архив останется. При ошибке — безопасный откат, если состояние подтверждено.'))return;
 busy=true;buttons();try{await request('/api/plans/apply',{request:confirmed.request,confirm_plan:true,ais:$('ais').checked});txt('applyStatus','Запрос принят, ожидайте подтверждения…');await refresh()}catch(e){fail(e)}finally{busy=false;buttons()}};
let refreshing=false,lastAction=null;
async function refresh(){if(refreshing)return;refreshing=true;try{
 status=await request('/api/status');const h=status.receiver;
 txt('state',h?.radio==='adapter_connected'?'Приём работает · план '+String(h.plan_id||'').slice(0,12):'Приём: '+(status.process_state||'неизвестно'));
 if(status.action?.name==='plan_apply'){
  txt('applyStatus',status.action.state+': '+status.action.message);
  if(lastAction!==status.action.state&&status.action.state!=='running')await refreshLibrary();
  lastAction=status.action.state;
 }
 }catch(e){status=null;txt('state','Админка недоступна')}finally{refreshing=false;buttons()}}
 async function boot(){try{const r=await request('/api/plans/catalogues');groups=r.catalogues;for(const g of groups)$('group').add(new Option(g.name,g.id));$('group').onchange();await refreshLibrary();$('loadActive').onclick();await refresh()}catch(e){fail(e)}}
 boot();setInterval(()=>{if(!document.hidden)refresh()},2000);
})()
