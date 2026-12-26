const assert=require('assert');
const {LiveGate,ArchiveGate,marker}=require('../pmw/audio_presentation.js');
const noise=new Int16Array(160).fill(1000),speech=new Int16Array(160).fill(20000),tail=new Int16Array(160).fill(17000);
let g=new LiveGate();
for(let i=0;i<100;i++)assert.equal(g.accept(noise,false,false).length,0);
let a=g.accept(speech,true,false);
assert.equal(a.length,1);assert.equal(a[0].length,1280);assert.equal(a[0][0],0);assert.equal(a[0][1279],1000);
a=g.accept(tail,true,false);assert.deepEqual(a[0],speech);
a=g.accept(noise,false,false);assert.equal(a[0].length,160);assert.equal(a[0][0],17000);assert.equal(a[0][159],0);
assert.deepEqual(g.accept(noise,false,true)[0],noise);
let ar=new ArchiveGate(),summary={start_sample:0,trigger_sample_index:16000,preroll_samples:16000,status:'open'};
const raw=new Int16Array(17600).fill(1000);raw.fill(20000,16000);
let played=[];
for(let i=0;i<raw.length;i+=1600)played.push(...ar.accept(raw.slice(i,i+1600),summary,false));
played.push(...ar.accept(new Int16Array(0),{...summary,status:'complete',reason:'squelch'},true));
const flat=played.flatMap(x=>Array.from(x));
assert.equal(flat.length,1920+1600);assert.equal(flat[0],0);assert.equal(flat[1920],20000);assert.equal(flat.at(-1),0);
assert.equal(raw[0],1000);assert.equal(raw.at(-1),20000);
assert.equal(marker({...summary,preroll_samples:5}),null);
ar.reset();assert.deepEqual(ar.accept(noise,{},true)[0],noise);
console.log('PASS live guard, active sample preservation, edge fades, full bypass, archive onset/tail copy, invalid marker raw');

// Hold only on events produced by the new SQL. Raw playback is untouched;
// a terminal gap or untrusted marker must release every held sample.
const raw2=new Int16Array(32000).fill(20000);raw2.fill(1000,22400);
const base={start_sample:0,trigger_sample_index:480,preroll_samples:480,playback_trim_max_samples:7680,status:'open'};
for(const [status,reason,trim,expected] of [['complete','squelch',7680,24320],['gap','gap',7680,32000],['complete','squelch',999999,32000]]){
 let a=new ArchiveGate(),out=[];
 for(let i=0;i<raw2.length;i+=3200)out.push(...a.accept(raw2.slice(i,i+3200),base,false));
 out.push(...a.accept(new Int16Array(0),{...base,status,reason,playback_trim_tail_samples:trim},true));
 const flat=out.flatMap(x=>Array.from(x));assert.equal(flat.length,expected);
 assert.equal(flat[10000],20000);assert.equal(flat[22399],20000);
 if(status==='gap')assert.equal(flat.at(-1),1000);
}
assert.equal(raw2.at(-1),1000);
console.log('PASS continuous noise tail trim, gap raw retention, malformed marker fail-open');
