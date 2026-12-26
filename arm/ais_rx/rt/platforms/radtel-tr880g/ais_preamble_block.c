#include "ais_preamble_block.h"
#include <string.h>
#define STRIDE 2u
#define NMS 96u
#define COARSE_MIN 202u
#define PEAK_MIN 300u
static bool before(uint32_t a,uint32_t b){return (int32_t)(a-b)<0;}
static bool have(uint32_t p,uint32_t head,unsigned n){return !before(head,p)&&head-p>=n;}
static bool service(const RtMlInput*in){if(in->service)in->service(in->ctx);return !(in->cancel&&in->cancel(in->ctx));}
void rt_pre_block_init(RtPreBlock*s,bool strict,bool quality){memset(s,0,sizeof *s);s->strict=strict;s->quality=quality;}
/* History for fractional fit +/-8 symbols, opening flag and peak.
 * No ADC copies in the detector; the DMA producer owns retention. */
uint32_t rt_pre_block_retain_from(const RtPreBlock*s){
 if(!s->initialized)return s->last_head;
 uint32_t p=s->next_train;
 if(s->peak_valid&&before(s->peak,p))p=s->peak;
 return p-s->epoch_base<72u?s->epoch_base:p-72u;
}
static bool finish_peak(RtPreBlock*s,const RtMlInput*in,uint32_t base,RtPbEmit emit,void*ctx){
 if(!s->peak_valid)return true;
 uint32_t p=s->peak;unsigned score=s->peak_score;s->peak_valid=false;
 s->peaks++;
 if(score<PEAK_MIN)return true;
 RtMlCandidate c;s->fits++;
 if(rt_pre_refine(in,p-base,score,&c)){
  if((int64_t)c.start_q16+40*263219LL>=(int64_t)in->count*65536 ||
     (int64_t)c.start_q16+8*263219LL<0)s->expired++;
  else if(s->quality&&!rt_pre_block_quality(in,&c))s->quality_reject++;
  else{s->confirmed++;if(emit)emit(ctx,base,&c);}
 }
 return service(in);
}
bool rt_pre_block_push(RtPreBlock*s,const RtMlInput*in,uint32_t base,bool final,RtPbEmit emit,void*ctx){
 if(!s||!in||!in->sample||in->count>32000u)return false;
 uint32_t head=base+in->count;
 if(s->initialized&&(before(head,s->last_head)||before(rt_pre_block_retain_from(s),base)||before(s->next_train,base)||
    (s->peak_valid&&before(s->peak,base)))){
  s->gaps++;s->initialized=false;
 }
 if(!s->initialized){s->epoch_base=s->next_train=base;s->peak_valid=false;s->initialized=true;}
 s->last_head=head;RtPreCoarse cache={0};
 /* The opening flag is always required. One rolling window evaluates
    the original 96-sample gate and exact 129-sample score without
    re-reading PA5 via an independent training correlator. */
 for(uint32_t p=s->next_train;have(p,head,RT_PB_FULL);p+=STRIDE){
  if((s->positions&63u)==0&&!service(in))goto cancel;
  if(s->peak_valid&&p-s->peak>=NMS&&!finish_peak(s,in,base,emit,ctx))goto cancel;
  unsigned hint=1,score=rt_pre_coarse_gated(&cache,in,p-base,COARSE_MIN,s->strict?0:&hint);
  s->positions++;if(hint)s->hints++;
  if(hint&&score<COARSE_MIN)s->flag_absent++;
  if(score>=COARSE_MIN&&(!s->peak_valid||score>s->peak_score)){s->peak_valid=true;s->peak=p;s->peak_score=score;}
  s->next_train=p+STRIDE;
 }
 if(final){
  if(!finish_peak(s,in,base,emit,ctx))goto cancel;
  s->initialized=false;
 }
 return true;
cancel:
 s->initialized=s->peak_valid=false;
 return false;
}
