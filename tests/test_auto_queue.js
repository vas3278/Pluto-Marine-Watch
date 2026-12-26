const assert=require('node:assert/strict');
const {AutoQueue}=require('../pmw/auto_queue.js');
let t=0;
const q=new AutoQueue(()=>t,3);
const a={id:'a',frequency_hz:156800000},b={id:'b',frequency_hz:156650000},c={id:'c',frequency_hz:156800000},d={id:'d',frequency_hz:156625000};
q.add(a);assert.equal(q.next(),a);
t=3000;q.add(b);t=5000;q.add(c);assert.equal(q.next(),null);
t=8000;q.finish();assert.equal(q.remaining(),2000);
t=9000;q.add(d);assert.equal(q.next(),null);
t=9999;assert.equal(q.next(),null);
t=10000;assert.equal(q.next(),b);
t=16000;q.finish();t=17999;assert.equal(q.next(),null);
t=18000;assert.equal(q.next(),c);
t=25000;q.finish();t=27000;assert.equal(q.next(),d);
q.reset();assert.equal(q.current,null);assert.equal(q.items.length,0);
for(const x of [a,b,c])assert.equal(q.add(x),true);
assert.equal(q.add(d),false);assert.equal(q.dropped,1);
console.log('PASS chronological queue, same-frequency separate messages, arrivals during pause, 2000 ms silence, overflow');

// Exercise the registered browser controller with an off-catalog recording.
// The same dense ID on another receiver cannot supply its display label.
async function testOffCatalogueVoice(){
 const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
 const elements=new Map(),callbacks=[],paths=[];
 const stub=()=>({value:'0.5',pause(){},addEventListener(){},setAttribute(){},replaceChildren(){},append(){}});
 const getElementById=id=>{if(!elements.has(id))elements.set(id,stub());return elements.get(id)};
 const archive={source:'south',archive:'archive',id:'custom',frequency_hz:155000000,kind:'VOICE',first_cursor:1,ordinal:1};
 const endpoints={'auto/boundary':[],'auto/arrivals?after=0':[archive],
  'auto/custom/pcm?after=0':{state:'open',next:1,pcm_hex:'',summary:{channel:4,channel_label:'CUSTOM S'}}};
 class AudioContext{
  constructor(){this.currentTime=1}
  createGain(){return {gain:{},connect(){}}}
  async resume(){}
 }
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../pmw/auto_listen.js'),'utf8'),{
  AutoQueue,PMWAudioPresentation:require("../pmw/audio_presentation.js"),AbortSignal,performance,window:{AudioContext,
   archivedChannelLabel:r=>r.channel_label},document:{getElementById,createElement:stub},
  setInterval:fn=>callbacks.push(fn),fetch:async url=>{
   const name=url.replace('/api/v1/desktop/','');paths.push(name);
   assert.ok(name in endpoints,name);return {ok:true,json:async()=>endpoints[name]};
  }
 });
 await getElementById('autoStart').onclick();
 await callbacks[0]();
 assert.deepEqual(paths,['auto/boundary','auto/arrivals?after=0','auto/custom/pcm?after=0']);
 assert.match(getElementById('autoStatus').textContent,/CH CUSTOM S.*155\.000 MHz.*south/);
 console.log('PASS off-catalogue voice autoplay uses the captured device/label');
}
testOffCatalogueVoice().catch(e=>{console.error(e);process.exitCode=1});
