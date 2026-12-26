/* Browser playback controller. One WebAudio timeline, archive player mutually exclusive. */
(() => {
 const el=id=>document.getElementById(id);
 const queue=new AutoQueue(),presentation=new PMWAudioPresentation.ArchiveGate();
 let selectedFrequency=0,generation=0,enabled=false,ctx=null,gain=null,nodes=new Set(),cursor=0,boundary=new Map(),busy=false,offset=0,tail=0,terminal=false,lastProgress=0,notice='';
 const key=x=>JSON.stringify([x.source,x.archive]);
 const label=x=>(x.channelLabel?'CH '+x.channelLabel+' · ':'')+(x.frequency_hz/1e6).toFixed(3)+' MHz · '+x.source;
 const get=async path=>{const r=await fetch('/api/v1/desktop/'+path,{signal:AbortSignal.timeout(8000)});if(r.status===503){nextArrivals=nextPlayback=performance.now()+1000;throw Error('Архив занят приёмом')}if(!r.ok)throw Error('HTTP '+r.status);return r.json()};
 function silence(){presentation.reset();for(const n of nodes){try{n.stop()}catch{}}nodes.clear();tail=ctx?.currentTime||0}
 let lastPlayed=null,nextArrivals=0,nextPlayback=0;
 function stop(){generation++;enabled=false;silence();queue.reset();notice='';el('autoStart').setAttribute('aria-pressed','false');render()}
 let lastRender=null,lastList=null;
 function render(){
  const item=queue.current,wait=queue.remaining(),next=queue.items[0];
  const status=!enabled?'Авто выключено':item?label(item)+' · '+(item.delayed?'ИЗ ЗАПИСИ':'ПО МЕРЕ ПРИЁМА')+(terminal?' · завершение':''):wait?'Пауза '+(wait/1000).toFixed(1)+' с'+(next?' → '+label(next):''):'Ожидание нового сообщения';
  const count='Очередь: '+queue.items.length+' | Пропущено: '+queue.dropped+(notice?' | '+notice:'');
  const disabled=!(lastPlayed||queue.last),stamp=JSON.stringify([status,count,disabled]);
  if(stamp!==lastRender){lastRender=stamp;el('autoStatus').textContent=status;el('autoCount').textContent=count;el('autoReplay').disabled=disabled}
  const labels=queue.items.slice(0,20).map(label),list=JSON.stringify(labels);
  if(list!==lastList){lastList=list;el('autoList').replaceChildren();for(const text of labels){const p=document.createElement('div');p.textContent=text;el('autoList').append(p)}}
 }
 function schedule(samples){
  if(!samples.length)return;
  const buffer=ctx.createBuffer(1,samples.length,16000),out=buffer.getChannelData(0);
  for(let i=0;i<samples.length;i++)out[i]=samples[i]/32768;
  const n=ctx.createBufferSource();n.buffer=buffer;n.connect(gain);nodes.add(n);n.onended=()=>{nodes.delete(n);n.disconnect()};
  const start=Math.max(ctx.currentTime+.04,tail);n.start(start);tail=start+buffer.duration;
 }
 async function start(frequency=0){
  window.stopLiveListening?.();stop();window.clearChannelHistory?.();selectedFrequency=frequency;const token=generation;el('player').pause();
  try{
   if(!ctx){ctx=new (window.AudioContext||window.webkitAudioContext)();gain=ctx.createGain();gain.connect(ctx.destination)}
   await ctx.resume();gain.gain.value=Number(el('autoVolume').value);
   const bounds=await get('auto/boundary');
   if(token!==generation)return;
   boundary=new Map(bounds.map(x=>[key(x),x.cursor]));
   nextArrivals=nextPlayback=0;
   cursor=bounds.length===1&&bounds[0].local_cursor===true?bounds[0].cursor:0;enabled=true;el('autoStart').setAttribute('aria-pressed','true');render();
  }catch(e){if(token===generation){stop();notice='Ошибка запуска: '+e.message;el('autoCount').textContent=notice}}
 }
 function skip(){if(!enabled||!queue.current)return;generation++;silence();queue.finish();terminal=false;render()}
 async function tick(){
  if(!enabled||busy)return;busy=true;const token=generation;
  try{
   let arrivals=[];
   if(performance.now()>=nextArrivals){
    arrivals=await get('auto/arrivals?after='+cursor);if(token!==generation)return;
    nextArrivals=performance.now()+350;
   }
   for(const a of arrivals){cursor=a.ordinal;if(a.kind==='LOSS'){notice='Архив вытеснил '+a.lost+' блоков';continue}if((selectedFrequency&&a.frequency_hz!==selectedFrequency)||a.kind!=='VOICE'||a.first_cursor<=(boundary.get(key(a))||0))continue;
    a.delayed=Boolean(queue.current||queue.items.length||queue.remaining());queue.add(a);
   }
   if(queue.current&&terminal&&!nodes.size&&ctx.currentTime>=tail){lastPlayed=queue.current;queue.finish();terminal=false}
   if(!queue.current){const item=queue.next();if(item){offset=0;tail=ctx.currentTime;terminal=false;presentation.reset();lastProgress=performance.now();nextPlayback=0}}
   const item=queue.current;
   if(item&&!terminal&&ctx.currentTime+1.5>=tail&&performance.now()>=nextPlayback){
    const data=await get('auto/'+item.id+'/pcm?after='+offset);if(token!==generation)return;
    if(data.state==='error')throw Error(data.reason||'recording error');
    if(data.summary)item.channelLabel=window.archivedChannelLabel?.(data.summary)||'';
    if(!Number.isInteger(data.next)||data.next<offset)throw Error('sequence');
    for(const samples of presentation.accept(PMWAudioPresentation.pcmFromHex(data.pcm_hex),data.summary,data.state==='end'))schedule(samples);
    if(data.next!==offset)lastProgress=performance.now();else nextPlayback=performance.now()+350;offset=data.next;
    terminal=data.state==='end';if(data.gap)notice='Разрыв записи';
    if(!terminal&&performance.now()-lastProgress>15000)throw Error('Нет продолжения записи 15 с');
   }
  }catch(e){if(token===generation){notice=e.message;if(queue.current&&performance.now()-lastProgress>15000){silence();queue.finish();terminal=false}}}
  finally{busy=false;render()}
 }
 el('autoReplay').onclick=()=>{const item=lastPlayed||queue.last;if(!item)return;window.openChannelHistory?.(item.frequency_hz,item.channelLabel,item.id);};
 el('autoStart').onclick=()=>start();window.startArchiveFrequency=f=>start(Number(f));el('autoStop').onclick=()=>{window.stopLiveListening?.();stop();el('player').pause()};el('autoSkip').onclick=skip;
 el('autoVolume').oninput=()=>{if(gain)gain.gain.value=Number(el('autoVolume').value)};
 el('player').addEventListener('play',()=>{if(enabled)stop()});
 window.stopAutoListening=stop;
 setInterval(tick,200);setInterval(()=>{if(enabled&&!document.hidden)render()},100);
 render();
})();
