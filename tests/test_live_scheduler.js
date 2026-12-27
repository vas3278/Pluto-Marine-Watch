/* Exercise the actual browser packet scheduler with deterministic clocks.
 * Fake time makes several minutes of sender drift and TCP burst delivery fast;
 * the real Chromium end-to-end entry point is covered by browser_direct_live.py.
 */
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(process.argv[2]||'pmw/live_listen.js','utf8');
function fixture(){
 const elements=new Map(),starts=[],nodes=new Set();let now=0,aborts=0;
 function element(id){if(!elements.has(id))elements.set(id,{textContent:'',checked:id==='liveBypass',addEventListener(){}});return elements.get(id);}
 const ctx={state:'running',get currentTime(){return now/1000},createBuffer(_,n){const a=new Float32Array(n);return{getChannelData(){return a},length:n}},createBufferSource(){let stopped=false;const n={playbackRate:{value:1},connect(){},disconnect(){nodes.delete(n)},stop(){stopped=true},start(start){const record={start,end:start+n.buffer.length/16000/n.playbackRate.value,rate:n.playbackRate.value,pcm:n.buffer.getChannelData(0),cancelled:()=>stopped};starts.push(record);n.record=record;nodes.add(n)}};return n}};
 const window={},sandbox={window,document:{getElementById:element,addEventListener(){}},PMWAudioPresentation:require('../pmw/audio_presentation.js'),performance:{now:()=>now},Float32Array,Int16Array,Uint8Array,DataView,Math,Number,Infinity,Set,console};
 vm.createContext(sandbox);
 // No production test hooks; expose the actual lexical packet entry only in VM.
 vm.runInContext(source.replace(/\}\)\(\);\s*$/,"window.fixture={packet,init:(c,a)=>{ctx=c;gain={};session={frequency:156675000,abort:{abort:a}};return session;}};})();"),sandbox);
 const s=window.fixture.init(ctx,()=>aborts++),connection={cursor:-1,minOffset:Infinity};
 function feed(i,publication,arrival,age=0){now=arrival;for(const n of [...nodes])if(n.record.end<=now/1000){n.onended?.();}const pcm=new Uint8Array(1280);new DataView(pcm.buffer).setInt16(0,(i%30000)+1,true);window.fixture.packet({type:'LIVE_PCM',frequency_hz:s.frequency,sample_rate_hz:16000,active:false,cursor:i,published_ms:publication,age_ms:age},pcm,s,connection)}
 return{feed,starts,diag:()=>window.livePlaybackDiagnostics(),aborts:()=>aborts};
}
function stream(period){
 const f=fixture();let last=0;
 for(let i=0;i<6000;i++){
  const t=i*period+1000,delay=i%23===8?75:i%23===9?35:0;
  last=Math.max(last,t+delay);try{f.feed(i,t,last)}catch(e){throw Error(`frame ${i}, ${(i*period/1000).toFixed(2)} s: ${e.message}`)}
 }
 const d=f.diag();assert.equal(f.aborts(),0);assert.equal(d.gaps,0,JSON.stringify(d));assert.equal(d.frames,6000);assert.equal(d.droppedBlocks,0);assert.ok(d.maxQueuedMs<=300&&d.maxEstimatedLagMs<=350);assert.ok(d.maxPlaybackRateDelta<=.010000000001);
 for(let i=0;i<f.starts.length;i++){const x=f.starts[i];assert.equal(x.pcm.length,640);assert.equal(x.pcm[0],(i%30000+1)/32768);if(i)assert.ok(Math.abs(x.start-f.starts[i-1].end)<1e-8,`noncontiguous block ${i}`)}
 console.log('period',period,'ms, frames',d.frames,'gaps',d.gaps,'max queue',d.maxQueuedMs.toFixed(2),'max estimated lag',d.maxEstimatedLagMs.toFixed(2),'max rate correction',d.maxPlaybackRateDelta.toFixed(5));
}
stream(39.8);stream(40.2);
// An impossible instant burst must remain bounded and recover without HTTP abort.
const f=fixture();f.feed(0,1000,1000);for(let i=1;i<=20;i++)f.feed(i,1040,1040);
let d=f.diag();assert.ok(d.localResyncs>0);assert.equal(f.aborts(),0);assert.ok(d.maxQueuedMs<=300&&d.maxEstimatedLagMs<=350);
// Over-age input is dropped rather than reconnecting or playing old PCM.
const before=d.frames;f.feed(21,1080,1450,300);d=f.diag();assert.equal(d.frames,before);assert.ok(d.droppedBlocks>0);assert.equal(f.aborts(),0);
f.feed(22,1490,1490);d=f.diag();assert.equal(d.frames,before+1);assert.equal(f.aborts(),0);assert.ok(d.recentFaults.some(x=>x.cause==='queue_limit'));assert.ok(d.recentFaults.some(x=>x.cause==='packet_age_limit'));assert.ok(d.recentFaults.length<=32);console.log('overload/stale recovery',JSON.stringify(d));

// Permanently stale input cannot strand a healthy-looking HTTP connection.
const stuck=fixture();stuck.feed(0,1000,1000);for(let i=1;i<=53;i++)stuck.feed(i,1000+i*40,1300+i*40,0);
assert.equal(stuck.diag().gaps,1);assert.equal(stuck.diag().localReconnects,1);assert.equal(stuck.aborts(),1);console.log('sustained stale stream reconnects once');
