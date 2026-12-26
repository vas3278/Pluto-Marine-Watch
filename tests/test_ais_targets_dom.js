const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Elem{
  constructor(){this.textContent='';this.children=[];this.style={};this.dataset={}}
  append(...x){this.children.push(...x)}
  replaceChildren(...x){this.children=x}
  get childElementCount(){return this.children.length}
  get text(){return this.textContent+this.children.map(x=>typeof x==='string'?x:x.text).join('\n')}
}
const nodes={aisList:new Elem(),details:new Elem()};
const doc={getElementById:id=>nodes[id],createElement:()=>new Elem(),createDocumentFragment:()=>new Elem()};
const sandbox={document:doc,window:{}};vm.createContext(sandbox);vm.runInContext(fs.readFileSync('pmw/ais_targets.js','utf8'),sandbox);
const ui=sandbox.window.PMWAIS;
ui.render([], {ais:'waiting_signal'});
assert.match(nodes.details.text,/Нет подтверждённых целей/);
ui.render([{mmsi:'123456700',name:'TEST VESSEL',position:{lat:60,lon:30},cog:123.4,sog:1.5,position_age_seconds:3}],{ais:'receiving',ais_stats:{crc_valid:1,ais1:1}});
assert.match(nodes.details.text,/TEST VESSEL · MMSI 123456700/);
assert.match(nodes.details.text,/60.00000, 30.00000/);
assert.match(nodes.details.text,/UTC не синхронизировано/);
assert.doesNotMatch(nodes.details.text,/CPA|Дальность/);
ui.render([{mmsi:'123456700',position:null,stale:true}],{ais:'waiting_signal'});
assert.match(nodes.details.text,/Координаты отсутствуют · позиция неактуальна/);
console.log('PASS: receive-only AIS DOM fixture');
