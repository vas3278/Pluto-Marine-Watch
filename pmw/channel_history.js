/* Shared archive transport controls; stable event identity across refreshes. */
(() => {
 const el=id=>document.getElementById(id),player=el('player');
 let selected=null,frequency=0,channel='',generation=0,busy=false,checking=false,backoff=0,neighborCursor=null,neighborAt=-Infinity;
 const query=async(direction,anchor=null)=>{
  if(performance.now()<backoff)throw Error('Приёмник занят; повторите позже');
  const p=new URLSearchParams({frequency_hz:String(frequency),direction});
  if(anchor)p.set('anchor',anchor);
  const r=await fetch('/api/v1/desktop/history?'+p,{signal:AbortSignal.timeout(8000)});
  if(r.status===503){backoff=performance.now()+1000;throw Error('Приёмник занят; повторите позже')}
  if(!r.ok)throw Error('HTTP '+r.status);const row=await r.json();await PMWRecordingClock.refresh();return row;
 };
 function controls(older=false,newer=false){
  el('historyOlder').disabled=busy||!selected||!older;
  el('historyNewer').disabled=busy||!selected||!newer;
  el('historyLatest').disabled=busy||!frequency;
  el('historyRestart').disabled=busy||!selected;
  el('historyLive').disabled=!frequency;
 }
 function updatePlayer(){el('historyPlayback').textContent=selected?(player.ended?'Конец записи':player.paused?'Пауза':'Воспроизведение')+' · '+Math.floor(player.currentTime||0)+' / '+Math.floor(Number.isFinite(player.duration)?player.duration:selected.duration_ms/1000)+' с':'';el('historyToggle').disabled=!selected;el('historyToggle').textContent=player.paused?'▶ Слушать':'Ⅱ Пауза'}
 function clear(){
  generation++;busy=false;selected=null;frequency=0;channel='';neighborCursor=null;neighborAt=-Infinity;
  el('historyTitle').textContent='Архив канала не выбран';el('historyMessage').textContent='';
  controls();updatePlayer();
 }
 async function neighbors(token){
  const cursor=window.pmwArchiveCursor?.()??null;
  const anchor=selected.id,older=await query('older',anchor);
  if(token!==generation)return;
  const newer=await query('newer',anchor);
  if(token!==generation)return;
  busy=false;controls(Boolean(older),Boolean(newer));neighborCursor=cursor;neighborAt=performance.now();
 }
 async function navigate(direction,anchor=null){
  if(!frequency)return;
  const token=++generation;busy=true;controls();
  el('historyMessage').textContent='Загрузка…';
  try{
   let row;
   try{row=await query(direction,anchor)}
   catch(error){
    if(token!==generation||performance.now()>=backoff)throw error;
    // One bounded retry for an explicit operator request; no periodic retries.
    await new Promise(resolve=>setTimeout(resolve,Math.max(0,backoff-performance.now())+10));
    if(token!==generation)return;
    row=await query(direction,anchor);
   }
   if(token!==generation)return;
   if(!row){
    el('historyMessage').textContent=direction==='older'?'Более ранних записей нет':direction==='newer'?'Более новых записей нет':'Нет доступных записей';
    busy=false;controls();
    if(selected)await neighbors(token);
    return;
   }
   selected=row;
   const captured=window.archivedChannelLabel?.(row);
   const title=(captured?'CH '+captured+' · ':'')+(frequency/1e6).toFixed(3)+' MHz';
   const details=[row.simulated?'СИМУЛЯЦИЯ':'АРХИВ',row.device_id,PMWRecordingClock.format(row),(row.duration_ms/1000).toFixed(1)+' с',row.status==='gap'?'РАЗРЫВ':''].filter(Boolean).join(' | ');
   el('historyTitle').textContent=title;el('historyMessage').textContent=details;
   el('playing').textContent=title+' · Архив';el('audioSelection').textContent=title+' | '+details;
   player.src='/api/v1/desktop/events/'+row.id+'/audio.wav?presentation=1';updatePlayer();
   player.play().catch(()=>{if(token===generation)el('historyMessage').textContent=details+' | Нажмите ▶ для воспроизведения'});
   await neighbors(token);
  }catch(e){if(token===generation){busy=false;controls();el('historyMessage').textContent='Архив недоступен: '+e.message}}
 }
 window.openChannelHistory=(f,ch,id=null)=>{
  window.stopLiveListening?.();window.stopAutoListening?.();player.pause();clear();frequency=Number(f);channel=String(ch||'?');
  el('historyTitle').textContent='CH '+channel+' · '+(frequency/1e6).toFixed(3)+' MHz';
  navigate(id?'current':'latest',id);
 };
 window.clearChannelHistory=clear;
 el('historyToggle').onclick=()=>{if(!selected)return;if(player.paused)player.play().catch(()=>{});else player.pause()};
 for(const name of ['play','pause','timeupdate','ended','loadedmetadata'])player.addEventListener(name,updatePlayer);
 el('historyOlder').onclick=()=>navigate('older',selected?.id);
 el('historyNewer').onclick=()=>navigate('newer',selected?.id);
 el('historyLatest').onclick=()=>navigate('latest');
 el('historyRestart').onclick=()=>{if(selected){player.currentTime=0;player.play().catch(()=>{})}};
 el('historyLive').onclick=()=>{const f=frequency;player.pause();clear();if(f)window.listenFrequency?.(f)};
 setInterval(async()=>{if(document.hidden||!selected||busy||checking||performance.now()<backoff)return;const cursor=window.pmwArchiveCursor?.()??null;if(cursor!==null&&cursor===neighborCursor&&performance.now()-neighborAt<30000)return;checking=true;const token=generation;try{await neighbors(token)}catch{}finally{checking=false}},2000);
 player.addEventListener('error',()=>{if(selected)el('historyMessage').textContent='Запись не воспроизводится'});
 clear();
})();
