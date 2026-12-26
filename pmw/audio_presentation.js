/* Playback only. Input PCM/archival bytes are never mutated. */
(() => {
 'use strict';
 const GUARD=1280, FADE=128, ARCHIVE_GUARD=1920;
 function concat(a,b){const x=new Int16Array(a.length+b.length);x.set(a);x.set(b,a.length);return x}
 function fade(samples,head=false,tail=false){
  if(!head&&!tail)return samples;
  const out=samples.slice(),n=Math.min(FADE,head&&tail?Math.floor(out.length/2):out.length);
  for(let i=0;i<n;i++){
   if(head)out[i]=Math.round(out[i]*i/n);
   if(tail){const j=out.length-1-i;out[j]=Math.round(out[j]*i/n)}
  }
  return out;
 }
 class LiveGate{
  constructor(){this.reset()}
  reset(){this.guard=new Int16Array(0);this.pending=null;this.active=false;this.first=false}
  accept(samples,active,bypass){
   if(bypass)return samples.length?[samples]:[];
   const out=[];
   if(active){
    if(!this.active){
     if(this.guard.length)out.push(fade(this.guard,true,false));
     this.first=!this.guard.length;
     this.guard=new Int16Array(0);this.active=true;
    }
    if(this.pending?.length){out.push(fade(this.pending,this.first,false));this.first=false}
    this.pending=samples;
   }else{
    if(this.active&&this.pending?.length)out.push(fade(this.pending,this.first,true));
    this.pending=null;this.active=false;this.first=false;
    this.guard=concat(this.guard,samples).slice(-GUARD);
   }
   return out;
  }
 }
 function pcmFromHex(hex){
  if(typeof hex!=='string'||hex.length%4||hex.length>131072||!/^[0-9a-f]*$/i.test(hex))throw Error('PCM format');
  const out=new Int16Array(hex.length/4);
  for(let i=0;i<out.length;i++)out[i]=parseInt(hex.slice(i*4,i*4+2),16)+256*parseInt(hex.slice(i*4+2,i*4+4),16);
  return out;
 }
 function marker(summary){
  const p=summary?.preroll_samples,a=summary?.start_sample,b=summary?.trigger_sample_index;
  return Number.isInteger(p)&&p>=0&&p<=80000&&Number.isInteger(a)&&Number.isInteger(b)&&a>=0&&b-a===p?p:null;
 }
 class ArchiveGate{
  constructor(){this.reset()}
  reset(){this.started=false;this.valid=false;this.skip=0;this.pending=new Int16Array(0);this.first=true;this.tailHold=0}
  accept(samples,summary,terminal){
   if(!this.started){const p=marker(summary);this.valid=p!==null;this.skip=this.valid?Math.max(0,p-ARCHIVE_GUARD):0;this.first=summary?.continued!==true;const m=summary?.playback_trim_max_samples;this.tailHold=this.valid&&Number.isInteger(m)&&m>0&&m<=7680?m:0;this.started=true}
   if(!this.valid)return samples.length?[samples]:[];
   const skip=Math.min(this.skip,samples.length);this.skip-=skip;
   const data=concat(this.pending,samples.subarray(skip));
   const requested=summary?.playback_trim_tail_samples;
   const trim=terminal&&summary?.status==='complete'&&summary?.reason==='squelch'&&Number.isInteger(requested)&&requested>0&&requested<=this.tailHold&&requested<data.length?requested:0;
   const tail=terminal?trim:Math.min(FADE+this.tailHold,data.length);
   const out=data.slice(0,data.length-tail);this.pending=terminal?new Int16Array(0):data.slice(data.length-tail);
   if(!out.length)return [];
   const result=fade(out,this.first,terminal&&summary?.status==='complete'&&summary?.reason==='squelch');
   this.first=false;return [result];
  }
 }
 const api={LiveGate,ArchiveGate,pcmFromHex,fade,marker};
 if(typeof module!=='undefined')module.exports=api;
 if(typeof window!=='undefined')window.PMWAudioPresentation=api;
})();
