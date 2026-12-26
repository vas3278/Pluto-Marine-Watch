#include "ais_smart.h"
#include "ais_rate.h"
#include <string.h>
_Static_assert(sizeof(RtAisSmart)<=304,"SMART RAM budget");
void rt_ais_smart_reset(RtAisSmart*s){RtTimeSync*t=s->time;memset(s,0,sizeof *s);s->time=t;}
void rt_ais_smart_bind(RtAisSmart*s,RtTimeSync*t){s->time=t;}
uint64_t rt_ais_smart_clock(RtAisSmart*s,uint32_t now){return s->time?s->time->mono:now;}
void rt_ais_smart_tune(RtAisSmart*s,uint32_t now){s->tune_us=rt_ais_smart_clock(s,now);s->tune_pending=true;s->capture_valid=false;}
void rt_ais_smart_ready(RtAisSmart*s,unsigned channel,uint32_t now){
 uint64_t mono=rt_ais_smart_clock(s,now);
 if(s->tune_pending&&channel<2){
  uint64_t dt=mono-s->tune_us;s->tune_pending=false;
  if(dt>23000u){s->rf_slow=true;s->retry_us=mono+60000000u;}
  else{s->ready_mask|=(uint8_t)(1u<<channel);if(dt>s->worst_ready_us)s->worst_ready_us=(uint16_t)dt;}
 }
}
void rt_ais_smart_capture(RtAisSmart*s,unsigned channel,uint32_t now){
 rt_ais_smart_ready(s,channel,now);s->capture_us=s->time?s->time->raw:now;s->capture_valid=true;
}
static uint32_t bits(const uint8_t*p,unsigned i,unsigned n){uint32_t x=0;while(n--){x=x*2u+((p[i/8]>>(7u-i%8u))&1u);i++;}return x;}
uint64_t rt_ais_smart_slot(const RtAisSmart*s,uint64_t us,uint32_t*elapsed){
 if(!s->time){if(elapsed)*elapsed=0;return 0;}
 return rt_time_slot(s->time,us,elapsed);
}
void rt_ais_smart_quality(RtAisSmart*s){
 if(!s->time)return;
 bool good=rt_time_qualified(s->time);
 if(s->phase_epoch!=s->time->epoch||(!good&&s->locked)){
  memset(s->map,0,sizeof s->map);s->generation++;s->phase_epoch=s->time->epoch;s->locked=false;s->active=false;
 }
 if(good&&!s->locked){s->locked=true;s->lock_us=s->time->mono;}
}
void rt_ais_smart_packet(RtAisSmart*s,unsigned q,const uint8_t*p,unsigned n,uint32_t base,int32_t start){
 if(!s->time||!s->capture_valid||q>1||n<7)return;
 if(s->time->raw<s->capture_us)return;
 /* Fixed-channel capture can run past the 32-bit sample counter. Recover
    its high word from the independent nominal timer (same HICK). */
 uint64_t expected=(s->time->raw-s->capture_us)*75u/RT_ML_TIMER_DIV;
 uint64_t ext=(expected&~UINT64_C(0xffffffff))|base;
 if(ext>expected&&ext-expected>UINT64_C(0x80000000)&&ext>=UINT64_C(0x100000000))ext-=UINT64_C(0x100000000);
 else if(expected>ext&&expected-ext>UINT64_C(0x80000000))ext+=UINT64_C(0x100000000);
 if((int64_t)ext*65536+start<0)return;
 uint64_t raw=rt_time_sample_raw(s->capture_us,ext,start);
 bool observed=rt_time_phase(s->time,raw);
 rt_ais_smart_quality(s);
 if(!observed||!s->locked||n!=23)return;
 unsigned type=bits(p,0,6);uint32_t m=bits(p,8,30);
 /* Class A SOTDMA reports 1/2. Unknown, ITDMA and CSTDMA never create
  * a fictitious reservation. Keep independent sources even on collision. */
 if((type!=1&&type!=2)||!m||m>999999999u)return;
 uint32_t slot=(uint32_t)rt_time_packet_slot(s->time,rt_time_at(s->time,raw));
 unsigned timeout=bits(p,151,3),offset=bits(p,154,14);
 uint32_t next=timeout?slot+2250u:offset&&offset<2250u?slot+offset:0;
 RtAisReservation*map=s->map[q];int index=-1,empty=-1;unsigned oldest=0;
 for(unsigned i=0;i<RT_AIS_SMART_PER_CH;i++){
  if(map[i].mmsi==m){index=(int)i;break;}
  if(!map[i].mmsi&&empty<0)empty=(int)i;
  if(map[i].slot<map[oldest].slot)oldest=i;
 }
 if(index<0){if(!next)return;index=empty>=0?empty:(int)oldest;}
 map[index]=next?(RtAisReservation){next,m,(uint8_t)(timeout?timeout:1u)}:(RtAisReservation){0};
 s->generation++;
}
