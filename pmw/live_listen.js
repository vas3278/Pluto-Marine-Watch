/* Direct selected-voice monitoring. Live-only gaps never affect archive/IQ. */
(() => {
 'use strict';
 const el=id=>document.getElementById(id), player=el('player');
 const LIMIT=.30, STALL=2000, LOOKAHEAD=.05, MAX_BYTES=131072;
 const gate=new PMWAudioPresentation.LiveGate();
 let ctx=null,gain=null,tail=0,nodes=new Set(),session=null,seq=0,gaps=0,reason='',maxQueued=0,maxAge=0,frames=0,gapReasons=Object.create(null),pauses=0;
 const set=(id,text)=>{if(el(id).textContent!==text)el(id).textContent=text};
 function report(state){
  set('liveStatus',session?('Эфир '+(session.frequency/1e6).toFixed(3)+' МГц · '+state):'Прямой эфир выключен');
  set('liveGaps','Разрывы эфира: '+gaps+(reason?' · '+reason:''));
  el('liveBypass').disabled=!session;
 }
 function silence(){for(const n of nodes){try{n.stop()}catch{}try{n.disconnect()}catch{}}nodes.clear();tail=ctx?.currentTime||0;gate.reset()}
 function stop(){
  const previous=session;
  if(previous){session=null;previous.abort?.abort();silence();el('liveBypass').checked=false;set('playing','Аудио не выбрано')}
  report('');
 }
 function reset(s,why){
  if(session!==s)return;
  // Only one report/abort per connection, even if a watchdog and decoder race.
  if(s.resetting)return;
  s.resetting=true;gaps++;reason=why;gapReasons[why]=(gapReasons[why]||0)+1;silence();s.abort?.abort();report('пересинхронизация');
 }
 function schedule(samples,age,bypass){
  if(!samples.length)return;
  if(ctx.state!=='running')throw Error('аудиоконтекст остановлен');
  const start=Math.max(ctx.currentTime+LOOKAHEAD,tail),end=start+samples.length/16000;
  const queue=end-ctx.currentTime;
  // Gated guard and one-block lookahead add at most ~90 ms to source age.
  const effectiveAge=age+queue*1000+(bypass?0:90);
  if(queue>LIMIT||effectiveAge>350)throw Error('устаревший звук / очередь');
  const buffer=ctx.createBuffer(1,samples.length,16000),out=buffer.getChannelData(0);
  for(let i=0;i<samples.length;i++)out[i]=samples[i]/32768;
  const node=ctx.createBufferSource();node.buffer=buffer;node.connect(gain);nodes.add(node);
  node.onended=()=>{nodes.delete(node);try{node.disconnect()}catch{}};
  node.start(start);tail=end;frames++;
  maxQueued=Math.max(maxQueued,queue*1000);maxAge=Math.max(maxAge,effectiveAge);
 }
 function packet(h,p,s,connection){
  if(h.type==='GAP')throw Error(h.reason==='receiver_busy'?'приоритет приёма':h.reason==='stale_live_audio'?'устаревший поток':'разрыв потока');
  if(h.type==='LIVE_CURSOR')return;
  const labels={receiver_queue:'очередь DMA',receiver_stats_stale:'статистика DMA устарела',live_ring_overrun:'разрыв потока',stale_live_audio:'устаревший поток'};
  if(h.type==='LIVE_PAUSE'){
   if(!Number.isSafeInteger(h.cursor))throw Error('неверный пакет эфира');
   connection.cursor=Math.max(connection.cursor,h.cursor);connection.minOffset=Infinity;
   pauses++;gaps++;reason=labels[h.reason]||'приоритет приёма';
   gapReasons[reason]=(gapReasons[reason]||0)+1;silence();report('пауза: '+reason);return;
  }
  if(h.type==='LIVE_STATE'){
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
  if(age>250)throw Error('устаревший поток');
  const samples=new Int16Array(p.length/2),v=new DataView(p.buffer,p.byteOffset,p.byteLength);
  for(let i=0;i<samples.length;i++)samples[i]=v.getInt16(i*2,true);
  const bypass=el('liveBypass').checked;
  for(const block of gate.accept(samples,h.active,bypass))schedule(block,age,bypass);
  report(bypass?'без SQL':h.active?'SQL открыт':'SQL закрыт');
 }
 async function one(s){
  const abort=new AbortController();s.abort=abort;s.resetting=false;
  let timer,reader,buffer=new Uint8Array(0);
  const connection={cursor:-1,minOffset:Infinity};
  const arm=()=>{clearTimeout(timer);timer=setTimeout(()=>reset(s,'задержка сети'),STALL)};
  try{
   arm();
   const r=await fetch('/api/v1/listen?frequency_hz='+s.frequency+'&realtime=1&monitor='+(el('liveBypass').checked?'raw':'sql'),{cache:'no-store',signal:abort.signal});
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
   const delay=reason==='вкладка скрыта'?150:750;
   if(session===s)await new Promise(resolve=>setTimeout(resolve,delay));
  }
 }
 async function start(f){
  f=Number(f);if(!Number.isSafeInteger(f)||f<=0)return;
  if(window.localReceiverLive?.()===false){window.startArchiveFrequency?.(f);return}
  if(session?.frequency===f&&ctx?.state==='running'){stop();return}
  stop();window.stopAutoListening?.();window.clearChannelHistory?.();player.pause();
  const s={frequency:f,id:++seq,abort:null,resetting:false};session=s;gaps=0;reason='';gapReasons=Object.create(null);maxQueued=maxAge=frames=pauses=0;
  set('playing','Эфир '+(f/1e6).toFixed(3)+' МГц');report('подключение');
  try{
   if(!ctx){ctx=new (window.AudioContext||window.webkitAudioContext)();gain=ctx.createGain();gain.connect(ctx.destination)}
   await ctx.resume();if(session!==s)return;
   gain.gain.value=Number(el('autoVolume').value);loop(s);
  }catch(e){if(session===s){reason=String(e.message||e);stop()}}
 }
 window.listenFrequency=start;
 window.stopLiveListening=stop;
 window.livePlaybackDiagnostics=()=>({frequency:session?.frequency??null,gaps,reason,gapReasons:{...gapReasons},pauses,frames,maxQueuedMs:maxQueued,maxEstimatedLagMs:maxAge,queuedMs:Math.max(0,(tail-(ctx?.currentTime||0))*1000)});
 el('autoVolume').addEventListener('input',()=>{if(gain)gain.gain.value=Number(el('autoVolume').value)});
 el('liveBypass').addEventListener('change',()=>{if(session)reset(session,'изменение SQL монитора')});
 player.addEventListener('play',()=>{if(session)stop()});
 document.addEventListener('visibilitychange',()=>{if(session&&document.hidden)reset(session,'вкладка скрыта')});
 report('');
})();
