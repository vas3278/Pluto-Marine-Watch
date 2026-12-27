/* Direct selected-voice monitoring. Live-only gaps never affect archive/IQ. */
(() => {
 'use strict';
 const el=id=>document.getElementById(id), player=el('player');
 const LIMIT=.30, STALL=2000, LOOKAHEAD=.05, RAW_LOOKAHEAD=.10, MAX_BYTES=131072;
 const gate=new PMWAudioPresentation.LiveGate();
 let ctx=null,gain=null,tail=0,nodes=new Set(),session=null,seq=0,gaps=0,reason='',maxQueued=0,maxAge=0,frames=0,gapReasons=Object.create(null),pauses=0;
 let continuous=false,meanLead=null,localResyncs=0,localReconnects=0,underruns=0,droppedBlocks=0,maxRateDelta=0;
 let faults=[],lastPacket=null,lastFrequency=null,lastMode=null;
 function trace(kind,detail={}){faults.push({kind,at_ms:Math.round(performance.now()),frequency:session?.frequency??lastFrequency,mode:el('liveBypass').checked?'raw':'sql',packet:lastPacket,queued_ms:Math.max(0,(tail-(ctx?.currentTime||0))*1000),...detail});if(faults.length>32)faults.shift()}
 const set=(id,text)=>{if(el(id).textContent!==text)el(id).textContent=text};
 function report(state){
  set('liveStatus',session?('Эфир '+(session.frequency/1e6).toFixed(3)+' МГц · '+state):'Прямой эфир выключен');
  set('liveGaps','Разрывы эфира: '+gaps+(reason?' · '+reason:''));
  el('liveBypass').disabled=!session;
 }
 function silence(){for(const n of nodes){try{n.stop()}catch{}try{n.disconnect()}catch{}}nodes.clear();tail=0;continuous=false;meanLead=null;gate.reset()}
 function stop(){
  const previous=session;
  if(previous){session=null;previous.abort?.abort();silence();el('liveBypass').checked=false;set('playing','Аудио не выбрано')}
  report('');
 }
 function reset(s,why){
  if(session!==s)return;
  // Only one report/abort per connection, even if a watchdog and decoder race.
  if(s.resetting)return;
  s.resetting=true;gaps++;reason=why;gapReasons[why]=(gapReasons[why]||0)+1;trace('transport_reset',{reason:why});silence();s.abort?.abort();report('пересинхронизация');
 }
 // The socket delivers PCM in bursts; the audio clock must not be re-based
 // on arrival of every packet. Start with a small reservoir, then join blocks
 // exactly end-to-start. A slow, bounded rate correction covers clock drift
 // only in the monitor (PCM, archive, FPGA and digital channels are untouched).
 function localGap(s,why,detail={}){
  trace('local_gap',{reason:why,...detail});
  if(!s.localFault){gaps++;localResyncs++;reason=why;gapReasons[why]=(gapReasons[why]||0)+1;s.localFaultSince=performance.now();}
  s.localFault=true;silence();report('пересинхронизация: '+why);
  // A permanently stale socket or clock offset must not leave the monitor
  // silent forever. Only reconnect when no playable PCM returned for 2 s.
  if(!s.resetting&&performance.now()-s.localFaultSince>=STALL){
   s.resetting=true;localReconnects++;s.abort?.abort();report('переподключение к головке');
  }
 }
 function schedule(samples,age,bypass,s){
  if(!samples.length)return false;
  if(ctx.state!=='running')throw Error('аудиоконтекст остановлен');
  const now=ctx.currentTime,lookahead=bypass?RAW_LOOKAHEAD:LOOKAHEAD;
  const duration=samples.length/16000,guard=bypass?0:90;
  // Expected SQL silence is not a continuous audio segment and is not a gap.
  if(continuous&&tail<=now){underruns++;localGap(s,'нехватка звука в буфере',{late_ms:Math.max(0,(now-tail)*1000),samples:samples.length});if(s.resetting)return false;}
  let lead=tail>now?tail-now:lookahead;
  meanLead=meanLead===null?lead:meanLead*.96+lead*.04;
  let rate=Math.max(.99,Math.min(1.01,1+(meanLead-lookahead)*.25));
  let start=now+lead,end=start+duration/rate,queue=end-now;
  let effectiveAge=age+queue*1000+guard;
  if(queue>LIMIT||effectiveAge>350){
   // Local recovery: discard the stale scheduled backlog, not the HTTP
   // connection. Accept this block only if it can still meet the age limit.
   localGap(s,'устаревший звук / очередь',{cause:queue>LIMIT?'queue_limit':'estimated_age_limit',packet_age_ms:age,planned_queue_ms:queue*1000,estimated_age_ms:effectiveAge,guard_ms:guard,samples:samples.length});
   if(s.resetting){droppedBlocks++;return false;}
   rate=1;meanLead=lookahead;start=now+lookahead;end=start+duration;
   queue=end-now;effectiveAge=age+queue*1000+guard;
   if(queue>LIMIT||effectiveAge>350){droppedBlocks++;return false;}
  }
  const buffer=ctx.createBuffer(1,samples.length,16000),out=buffer.getChannelData(0);
  for(let i=0;i<samples.length;i++)out[i]=samples[i]/32768;
  const node=ctx.createBufferSource();node.buffer=buffer;node.playbackRate.value=rate;node.connect(gain);nodes.add(node);
  node.onended=()=>{nodes.delete(node);try{node.disconnect()}catch{}};
  node.start(start);tail=end;frames++;continuous=true;s.localFault=false;
  maxQueued=Math.max(maxQueued,queue*1000);maxAge=Math.max(maxAge,effectiveAge);maxRateDelta=Math.max(maxRateDelta,Math.abs(rate-1));
  return true;
 }
 function packet(h,p,s,connection){
  if(h.type==='GAP')throw Error(h.reason==='receiver_busy'?'приоритет приёма':h.reason==='stale_live_audio'?'устаревший поток':'разрыв потока');
  if(h.type==='LIVE_CURSOR')return;
  const labels={receiver_queue:'очередь DMA',receiver_stats_stale:'статистика DMA устарела',live_ring_overrun:'разрыв потока',stale_live_audio:'устаревший поток'};
  if(h.type==='LIVE_PAUSE'){
   if(!Number.isSafeInteger(h.cursor))throw Error('неверный пакет эфира');
   connection.cursor=Math.max(connection.cursor,h.cursor);connection.minOffset=Infinity;
   pauses++;gaps++;reason=labels[h.reason]||'приоритет приёма';
   gapReasons[reason]=(gapReasons[reason]||0)+1;trace('server_pause',{reason:h.reason,cursor:h.cursor});silence();report('пауза: '+reason);return;
  }
  if(h.type==='LIVE_STATE'){
   if(h.disabled===true){stop();set('liveStatus','Канал отключён в ARM');return;}
   if(h.paused){report('пауза: '+(labels[h.paused]||'приоритет приёма'));return;}
   if(h.active===null){report('ожидание PCM');return;}
   if(!h.active&&!el('liveBypass').checked)connection.minOffset=Infinity;
   report(el('liveBypass').checked?'без SQL':h.active?'SQL открыт':'SQL закрыт');return;
  }
  if(h.type!=='LIVE_PCM'||h.frequency_hz!==s.frequency||h.sample_rate_hz!==16000||typeof h.active!=='boolean'||p.length%2||
     !Number.isSafeInteger(h.cursor)||h.cursor<=connection.cursor)throw Error('неверный пакет эфира');
  connection.cursor=h.cursor;
  const now=performance.now();
  if(!Number.isFinite(h.published_ms)||!Number.isFinite(h.age_ms)||h.age_ms<0)throw Error('нет отметки времени эфира');
  // Relative clock offset: rising delay versus the best observed transit.
  // Never claim synchronized clocks or a measured acoustic/RF latency.
  const offset=now-h.published_ms-h.age_ms;
  connection.minOffset=Math.min(connection.minOffset,offset);
  const age=h.age_ms+Math.max(0,offset-connection.minOffset);
  lastPacket={cursor:h.cursor,active:h.active,samples:p.length/2,published_ms:h.published_ms,server_age_ms:h.age_ms,estimated_age_ms:age};
  if(age>250){droppedBlocks++;localGap(s,'устаревший поток',{cause:'packet_age_limit'});return;}
  const samples=new Int16Array(p.length/2),v=new DataView(p.buffer,p.byteOffset,p.byteLength);
  for(let i=0;i<samples.length;i++)samples[i]=v.getInt16(i*2,true);
  const bypass=el('liveBypass').checked;
  let played=false;
  for(const block of gate.accept(samples,h.active,bypass))played=schedule(block,age,bypass,s)||played;
  if(!bypass&&!h.active){continuous=false;meanLead=null;}
  if(played||!s.localFault)report(bypass?'без SQL':h.active?'SQL открыт':'SQL закрыт');
 }
 async function one(s){
  const abort=new AbortController();s.abort=abort;s.resetting=false;s.localFault=false;
  let timer,reader,buffer=new Uint8Array(0);
  const connection={cursor:-1,minOffset:Infinity};
  const arm=()=>{clearTimeout(timer);timer=setTimeout(()=>reset(s,'задержка сети'),STALL)};
  try{
   arm();
   const r=await fetch('/api/v1/listen?frequency_hz='+s.frequency+'&realtime=1&monitor='+(el('liveBypass').checked?'raw':'sql'),{cache:'no-store',signal:abort.signal});
   if(r.status===409){try{if((await r.json()).error==='route_disabled'){stop();set('liveStatus','Канал отключён в ARM');return;}}catch{}}
   if(!r.ok){
     let code='HTTP '+r.status;
     if(r.status===503){
      try{const b=await r.json();code=({receiver_busy:'приоритет приёма',server_busy:'HTTP занят',stream_capacity:'лимит потоков'})[b.error]||code}catch{}
     }
     throw Error(code);
    }
   if(!r.body)throw Error('нет потока');
   reader=r.body.getReader();
   while(session===s&&!abort.signal.aborted){
    const {value,done}=await reader.read();
    if(done)throw Error('переподключение к головке');
    if(!value?.length)continue;
    arm();
    if(buffer.length+value.length>MAX_BYTES)throw Error('переполнение сети');
    const all=new Uint8Array(buffer.length+value.length);all.set(buffer);all.set(value,buffer.length);buffer=all;
    while(buffer.length>=12&&session===s&&!abort.signal.aborted){
     const v=new DataView(buffer.buffer,buffer.byteOffset,buffer.byteLength),nh=v.getUint32(4),np=v.getUint32(8);
     if(v.getUint32(0)!==0x504d5731||nh<1||nh>16384||np>32000)throw Error('неверный PMW1');
     if(buffer.length<12+nh+np)break;
     const h=JSON.parse(new TextDecoder().decode(buffer.subarray(12,12+nh)));
     const pcm=buffer.slice(12+nh,12+nh+np);buffer=buffer.slice(12+nh+np);
     packet(h,pcm,s,connection);
    }
   }
  }catch(e){if(session===s&&!s.resetting)reset(s,String(e.message||e))}
  finally{clearTimeout(timer);abort.abort();try{await reader?.cancel()}catch{}}
 }
 async function loop(s){
  while(session===s){
   if(document.hidden||ctx.state!=='running'){
    report(document.hidden?'пауза: вкладка скрыта':'нажмите ▶ для звука');
    await new Promise(resolve=>setTimeout(resolve,150));continue;
   }
   await one(s);
   // Reconnect more slowly under receiver pressure, instead of creating a request storm.
   const delay=s.switching?0:reason==='вкладка скрыта'?150:750;s.switching=false;
   if(session===s)await new Promise(resolve=>setTimeout(resolve,delay));
  }
 }
 async function start(f){
  f=Number(f);if(!Number.isSafeInteger(f)||f<=0)return;
  if(window.localReceiverLive?.()===false){window.startArchiveFrequency?.(f);return}
  if(session?.frequency===f&&ctx?.state==='running'){stop();return}
  stop();window.stopAutoListening?.();window.clearChannelHistory?.();player.pause();
  const s={frequency:f,id:++seq,abort:null,resetting:false};session=s;lastFrequency=f;lastMode='sql';faults=[];lastPacket=null;gaps=0;reason='';gapReasons=Object.create(null);maxQueued=maxAge=frames=pauses=localResyncs=localReconnects=underruns=droppedBlocks=maxRateDelta=0;
  set('playing','Эфир '+(f/1e6).toFixed(3)+' МГц');report('подключение');
  try{
   if(!ctx){ctx=new (window.AudioContext||window.webkitAudioContext)();gain=ctx.createGain();gain.connect(ctx.destination)}
   await ctx.resume();if(session!==s)return;
   gain.gain.value=Number(el('autoVolume').value);loop(s);
  }catch(e){if(session===s){reason=String(e.message||e);stop()}}
 }
 window.listenFrequency=start;
 window.stopLiveListening=stop;
 window.livePlaybackDiagnostics=()=>({scheduler:'pmw-live-scheduler-v3-diagnostics',frequency:session?.frequency??null,lastFrequency,lastMode,recentFaults:[...faults],lastPacket,gaps,reason,gapReasons:{...gapReasons},pauses,frames,localResyncs,localReconnects,underruns,droppedBlocks,maxPlaybackRateDelta:maxRateDelta,maxQueuedMs:maxQueued,maxEstimatedLagMs:maxAge,queuedMs:Math.max(0,(tail-(ctx?.currentTime||0))*1000)});
 el('autoVolume').addEventListener('input',()=>{if(gain)gain.gain.value=Number(el('autoVolume').value)});
 el('liveBypass').addEventListener('change',()=>{if(session){lastMode=el('liveBypass').checked?'raw':'sql';session.switching=true;session.resetting=true;session.localFault=false;silence();session.abort?.abort();report('смена режима SQL')}});
 player.addEventListener('play',()=>{if(session)stop()});
 // A local JSON export needs no console, password, server requests or PCM.
 if(document.createElement&&el('liveDock')?.append){const b=document.createElement('button');b.type='button';b.id='liveDiagnosticsExport';b.textContent='Диагностика эфира';b.title='Скачать локальную диагностику воспроизведения (без аудио)';b.addEventListener('click',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(window.livePlaybackDiagnostics(),null,2)+'\n'],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='pmw-live-browser-diagnostics.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});el('liveDock').append(b)}
 document.addEventListener('visibilitychange',()=>{if(session&&document.hidden)reset(session,'вкладка скрыта')});
 report('');
})();
