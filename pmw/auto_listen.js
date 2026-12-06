/* Browser playback controller. One WebAudio timeline, archive player mutually exclusive. */
(() => {
 const el=id=>document.getElementById(id);
 const queue=new AutoQueue();
 let selectedFrequency=0,generation=0,enabled=false,ctx=null,gain=null,nodes=new Set(),cursor=0,boundary=new Map(),plan=new Map(),busy=false,offset=0,tail=0,terminal=false,lastProgress=0,notice='';
 const key=x=>JSON.stringify([x.source,x.archive]);
 const label=x=>{const c=plan.get(x.frequency_hz);return (c?'CH '+c.channel:'CH ?')+' · '+(x.frequency_hz/1e6).toFixed(3)+' MHz · '+x.source};
 const get=async path=>{const r=await fetch('/api/v1/desktop/'+path,{signal:AbortSignal.timeout(8000)});if(!r.ok)throw Error('HTTP '+r.status);return r.json()};
 function silence(){for(const n of nodes){try{n.stop()}catch{}}nodes.clear();tail=ctx?.currentTime||0}
 let lastPlayed=null;
 function stop(){generation++;enabled=false;silence();queue.reset();notice='';el('autoStart').setAttribute('aria-pressed','false');render()}
 function render(){
  const item=queue.current,wait=queue.remaining(),next=queue.items[0];
  el('autoStatus').textContent=!enabled?'Авто выключено':item?label(item)+' · '+(item.delayed?'ИЗ ЗАПИСИ':'ПО МЕРЕ ПРИЁМА')+(terminal?' · завершение':''):wait?'Пауза '+(wait/1000).toFixed(1)+' с'+(next?' → '+label(next):''):'Ожидание нового сообщения';
  el('autoCount').textContent='Очередь: '+queue.items.length+' | Пропущено: '+queue.dropped+(notice?' | '+notice:'');
  el('autoReplay').disabled=!(lastPlayed||queue.last);el('autoList').replaceChildren();for(const item of queue.items.slice(0,20)){const p=document.createElement('div');p.textContent=label(item);el('autoList').append(p)}
 }
 function schedule(hex){
  if(typeof hex!=='string'||hex.length%4||hex.length>131072||!/^[0-9a-f]*$/i.test(hex))throw Error('PCM format');
  if(!hex.length)return;
  const buffer=ctx.createBuffer(1,hex.length/4,16000),out=buffer.getChannelData(0);
  for(let i=0;i<out.length;i++){let v=parseInt(hex.slice(i*4,i*4+2),16)+256*parseInt(hex.slice(i*4+2,i*4+4),16);out[i]=(v>=32768?v-65536:v)/32768}
  const n=ctx.createBufferSource();n.buffer=buffer;n.connect(gain);nodes.add(n);n.onended=()=>{nodes.delete(n);n.disconnect()};
  const start=Math.max(ctx.currentTime+.04,tail);n.start(start);tail=start+buffer.duration;
 }
 async function start(frequency=0){
  stop();window.clearChannelHistory?.();selectedFrequency=frequency;const token=generation;el('player').pause();
  try{
   if(!ctx){ctx=new (window.AudioContext||window.webkitAudioContext)();gain=ctx.createGain();gain.connect(ctx.destination)}
   await ctx.resume();gain.gain.value=Number(el('autoVolume').value);
   const [bounds,channels]=await Promise.all([get('auto/boundary'),get('channels')]);
   if(token!==generation)return;
   boundary=new Map(bounds.map(x=>[key(x),x.cursor]));plan=new Map(channels.map(x=>[x.frequency_hz,x]));
   cursor=bounds.length===1&&bounds[0].local_cursor===true?bounds[0].cursor:0;enabled=true;el('autoStart').setAttribute('aria-pressed','true');render();
  }catch(e){if(token===generation){stop();notice='Ошибка запуска: '+e.message;el('autoCount').textContent=notice}}
 }
 function skip(){if(!enabled||!queue.current)return;generation++;silence();queue.finish();terminal=false;render()}
 async function tick(){
  if(!enabled||busy)return;busy=true;const token=generation;
  try{
   const arrivals=await get('auto/arrivals?after='+cursor);if(token!==generation)return;
   for(const a of arrivals){cursor=a.ordinal;if(a.kind==='LOSS'){notice='Архив вытеснил '+a.lost+' блоков';continue}if((selectedFrequency&&a.frequency_hz!==selectedFrequency)||a.kind!=='VOICE'||a.first_cursor<=(boundary.get(key(a))||0))continue;
    const c=plan.get(a.frequency_hz);if(!c||!c.mode.includes('NFM'))continue;
    a.delayed=Boolean(queue.current||queue.items.length||queue.remaining());queue.add(a);
   }
   if(queue.current&&terminal&&!nodes.size&&ctx.currentTime>=tail){lastPlayed=queue.current;queue.finish();terminal=false}
   if(!queue.current){const item=queue.next();if(item){offset=0;tail=ctx.currentTime;terminal=false;lastProgress=performance.now()}}
   const item=queue.current;
   if(item&&!terminal&&ctx.currentTime+1.5>=tail){
    const data=await get('auto/'+item.id+'/pcm?after='+offset);if(token!==generation)return;
    if(data.state==='error')throw Error(data.reason||'recording error');
    if(!Number.isInteger(data.next)||data.next<offset)throw Error('sequence');
    schedule(data.pcm_hex);if(data.next!==offset)lastProgress=performance.now();offset=data.next;
    terminal=data.state==='end';if(data.gap)notice='Разрыв записи';
    if(!terminal&&performance.now()-lastProgress>15000)throw Error('Нет продолжения записи 15 с');
   }
  }catch(e){if(token===generation){notice=e.message;if(queue.current&&performance.now()-lastProgress>15000){silence();queue.finish();terminal=false}}}
  finally{busy=false;render()}
 }
 el('autoReplay').onclick=()=>{const item=lastPlayed||queue.last;if(!item)return;window.openChannelHistory?.(item.frequency_hz,plan.get(item.frequency_hz)?.channel,item.id);};
 el('autoStart').onclick=()=>start();window.listenFrequency=f=>start(Number(f));el('autoStop').onclick=()=>{stop();el('player').pause()};el('autoSkip').onclick=skip;
 el('autoVolume').oninput=()=>{if(gain)gain.gain.value=Number(el('autoVolume').value)};
 el('player').addEventListener('play',()=>{if(enabled)stop()});
 window.stopAutoListening=stop;
 setInterval(tick,200);setInterval(render,100);
 render();
})();
