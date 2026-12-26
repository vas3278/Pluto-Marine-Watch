const fs=require('fs'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync(require('path').join(__dirname,'../pmw/index.html'),'utf8');
class Element{
 constructor(tag='div'){this.tag=tag;this.childNodes=[];this.dataset={};this.hidden=false;this.value='';this.parent=null;this.scrollTop=0;this.listeners={};this.text=''}
 get children(){return this.childNodes.filter(x=>x instanceof Element&&x.tag!=='text')}
 get firstChild(){return this.childNodes[0]||null}
 get nextSibling(){return this.parent?.childNodes[this.parent.childNodes.indexOf(this)+1]||null}
 set textContent(t){this.replaceChildren();this.text=t}
 get textContent(){return this.text+this.childNodes.map(n=>n.textContent).join('')}
 append(...nodes){for(let n of nodes){if(typeof n==='string'){const v=new Element('text');v.text=n;n=v}if(n.tag==='fragment'){this.append(...n.childNodes);continue}this.insertBefore(n,null)}}
 insertBefore(n,at){if(n===at)return;n.remove();n.parent=this;this.childNodes.splice(at?this.childNodes.indexOf(at):this.childNodes.length,0,n);return n}
 remove(){if(this.parent){const i=this.parent.childNodes.indexOf(this);this.parent.childNodes.splice(i,1);this.parent=null}}
 replaceChildren(...n){for(const x of this.childNodes)x.parent=null;this.childNodes=[];this.text='';this.append(...n)}
 closest(){return panel}
 getBoundingClientRect(){const top=(this.parent?.childNodes.indexOf(this)||0)*80;return {top,bottom:top+80}}
 contains(x){return this===x||this.childNodes.some(n=>n.contains(x))}
 focus(){document.activeElement=this}
 addEventListener(k,f){this.listeners[k]=f}
 add(o){this.append(o)}
}
const panel=new Element();const nodes=Object.fromEntries(['pmwEvents','archiveStatus','radioLogStatus','log','q','ch'].map(x=>[x,new Element()]));
panel.append(...Object.values(nodes));const document={hidden:false,activeElement:null,querySelector:()=>({hidden:false,classList:{contains:()=>false}}),createElement:t=>new Element(t),createDocumentFragment:()=>new Element('fragment')};
let now=1000,queue=[],requests=0;
const ctx={document,el:id=>nodes[id],window:{archivedChannelLabel:r=>r.channel},channelLabels:new Map(),PMWRecordingClock:{format:()=>'-',refresh:async()=>{}},performance:{now:()=>now},AbortSignal,URLSearchParams,Option:function(t,v){const n=new Element('option');n.text=t;n.value=v;return n},fetch:()=>{requests++;return new Promise(resolve=>queue.push(resolve))},setInterval:()=>{}};
vm.createContext(ctx);
const a=html.slice(html.indexOf('let healthMode=null'),html.indexOf('let selected=null'));
let b=html.slice(html.indexOf('let eventBusy=false'),html.indexOf("el('q').addEventListener('input',()=>renderDesktopEvents())"));
vm.runInContext(a+b+';healthMode="network";',ctx);
const run=e=>vm.runInContext(e,ctx),row=(id,f)=>({id,frequency_hz:f,channel:'16',kind:'VOICE',playable:true,status:'complete'}),data=[row('a',156800000),row('b',156850000)];
function result(status,rows){queue.shift()({status,ok:status===200,json:async()=>rows})}
const tick=()=>new Promise(r=>setImmediate(r));
(async()=>{
 let p=run('desktopEvents()');result(200,data);await p;
 assert.strictEqual(nodes.pmwEvents.children.length,2);
 const first=nodes.pmwEvents.firstChild;first.children[2].focus();
 p=run('desktopEvents()');result(503,{});await p;
 assert.strictEqual(nodes.pmwEvents.firstChild,first);
 assert(nodes.archiveStatus.textContent.includes('занят'));
 now+=1100;p=run('desktopEvents()');result(200,data);await p;
 assert.strictEqual(nodes.pmwEvents.firstChild,first);assert(nodes.archiveStatus.hidden);
 p=run('desktopEvents()');result(200,[row('c',156800000),...data]);await p;
 assert.strictEqual(nodes.pmwEvents.children[1],first);assert.strictEqual(document.activeElement,first.children[2]);
 p=run('desktopEvents()');nodes.ch.value='156800000';await run('desktopEvents()');
 assert.strictEqual(queue.length,1);result(200,data);await p;await tick();
 assert.strictEqual(queue.length,1);result(200,[data[0]]);await tick();
 assert.strictEqual(nodes.pmwEvents.children.length,1);assert(nodes.archiveStatus.hidden);
 p=run('desktopEvents()');result(200,[]);await p;assert.strictEqual(nodes.pmwEvents.textContent,'Нет записей PMW1');
 p=run('load()');result(200,[{id:1,channel:'16',frequency_hz:156800000}]);await p;
 const radio=nodes.log.firstChild;
 p=run('load()');result(503,{});await p;assert.strictEqual(nodes.log.firstChild,radio);assert(!nodes.radioLogStatus.hidden);
 p=run('load()');result(200,[]);await p;assert.strictEqual(nodes.log.textContent,'Нет записей');assert(nodes.radioLogStatus.hidden);
 // Clear while a response from the previous archive is in flight.
 run('observedArchiveId="old"');
 p=run('desktopEvents()');run('observedArchiveId="new";resetArchiveJournal()');
 result(200,[data[0]]);await p;await tick();
 assert.strictEqual(nodes.pmwEvents.children.length,0);
 assert.strictEqual(queue.length,1);result(200,[row('new',156800000)]);await tick();
 assert.strictEqual(nodes.pmwEvents.children.length,1);assert.strictEqual(nodes.pmwEvents.firstChild.dataset.eventId,'new');
 console.log('journal actual JS: pressure/recovery, identity, focus, delayed filter, true empty, separate legacy log PASS');
})().catch(e=>{console.error(e);process.exit(1)});
