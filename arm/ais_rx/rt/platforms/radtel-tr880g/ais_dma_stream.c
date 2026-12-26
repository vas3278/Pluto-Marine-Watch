#include "ais_dma_stream.h"
#include <string.h>
static bool before(uint32_t a,uint32_t b){return (int32_t)(a-b)<0;}
void rt_as_init(RtAisDmaStream*s){memset(s,0,sizeof *s);rt_pre_block_init(&s->pre,false,true);}
uint32_t rt_as_frame_from(const RtPayloadStream*r,uint32_t epoch){
 return before(r->start_sample,epoch)?epoch:r->start_sample;
}
uint32_t rt_as_retain_from(const RtAisDmaStream*s){
 if(!s->active)return s->last_head;
 uint32_t p=s->pre.initialized?rt_pre_block_retain_from(&s->pre):s->epoch_base;
 for(unsigned i=0;i<RT_AS_LANES;i++)if(s->lane[i].status==RT_PS_ACTIVE){
  uint32_t q=rt_as_frame_from(&s->lane[i],s->epoch_base);
  if(before(q,p))p=q;
 }
 return p;
}
typedef struct {RtAisDmaStream*s;RtAsEvent emit;void*ctx;} Context;
static void finish(Context*c,RtPayloadStream*r){
 RtAisDmaStream*s=c->s;
 s->observations+=r->observations;s->trellis_steps+=r->trellis_steps;
 if(r->status==RT_PS_VALID)s->valid++;else s->failed++;
 if(c->emit)c->emit(c->ctx,r);
 r->status=RT_PS_IDLE;
}
static void abort_lanes(Context*c,RtPsStatus reason){
 for(unsigned i=0;i<RT_AS_LANES;i++)if(c->s->lane[i].status==RT_PS_ACTIVE){
  c->s->lane[i].status=(uint8_t)reason;finish(c,c->s->lane+i);
 }
}
static void candidate(void*ctx,uint32_t base,const RtMlCandidate*p){
 Context*c=ctx;RtAisDmaStream*s=c->s;s->candidates++;
 unsigned i=0;while(i<RT_AS_LANES&&s->lane[i].status==RT_PS_ACTIVE)i++;
 if(i==RT_AS_LANES){
  RtPayloadStream r;
  if(rt_ps_start(&r,base,p,true)){r.epoch_base=s->epoch_base;r.status=RT_PS_BUSY;s->busy++;finish(c,&r);}
  else{s->failed++;}
  return;
 }
 RtPayloadStream*r=s->lane+i;
 if(!rt_ps_start(r,base,p,true)){s->failed++;return;}
 r->epoch_base=s->epoch_base;
 unsigned n=0;for(i=0;i<RT_AS_LANES;i++)n+=s->lane[i].status==RT_PS_ACTIVE;
 if(n>s->peak_active)s->peak_active=n;
}
static bool advance(Context*c,const RtMlInput*in,uint32_t base,bool final){
 for(unsigned i=0;i<RT_AS_LANES;i++)if(c->s->lane[i].status==RT_PS_ACTIVE){
  RtPayloadStream*r=c->s->lane+i;RtPsStatus st=rt_ps_push(r,in,base,final);
  if(st!=RT_PS_ACTIVE)finish(c,r);
  if(st==RT_PS_CANCELED)return false;
 }
 return true;
}
bool rt_as_push(RtAisDmaStream*s,const RtMlInput*in,uint32_t base,bool final,RtAsEvent emit,void*ctx){
 if(!s||!in||!in->sample||in->count>32000u)return false;
 Context c={s,emit,ctx};uint32_t head=base+in->count;
 if(s->active&&(before(head,s->last_head)||before(rt_as_retain_from(s),base))){
  s->gaps++;abort_lanes(&c,RT_PS_GAP);rt_pre_block_init(&s->pre,false,true);s->active=false;
 }
 if(!s->active){s->epoch_base=base;s->active=true;}
 s->last_head=head;
 /* First finish old work, then find new candidates. Decoder scratch is
  * not nested inside the detector's fractional-fit stack. */
 if(!advance(&c,in,base,final))goto cancel;
 if(!rt_pre_block_push(&s->pre,in,base,final,candidate,&c))goto cancel;
 if(!advance(&c,in,base,final))goto cancel;
 if(final)s->active=false;
 return true;
cancel:
 abort_lanes(&c,RT_PS_CANCELED);rt_pre_block_init(&s->pre,false,true);s->active=false;return false;
}
