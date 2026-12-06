/* One audible message at a time; monotonic clock injected for deterministic tests. */
class AutoQueue {
 constructor(clock=()=>performance.now(),capacity=256){this.clock=clock;this.capacity=capacity;this.reset()}
 reset(){this.items=[];this.current=null;this.until=0;this.dropped=0;this.last=null}
 add(item){if(this.items.length>=this.capacity){this.dropped++;return false}this.items.push(item);return true}
 next(){if(this.current||this.clock()<this.until||!this.items.length)return null;return this.current=this.items.shift()}
 finish(){if(!this.current)return;this.last=this.current;this.current=null;this.until=this.clock()+2000}
 remaining(){return Math.max(0,this.until-this.clock())}
}
if(typeof module!=='undefined')module.exports={AutoQueue};
