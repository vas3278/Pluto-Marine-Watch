#include "time_sync.h"
#include "ais_rate.h"
#include <string.h>
#define Q24 16777216u
#define SLOT3 80000
#define DAY_MS 86400000u
_Static_assert(sizeof(RtTimeSync)<=112,"time service RAM");
static int32_t abs32(int32_t x){return x<0?-x:x;}
static void rate(RtTimeSync*s,int32_t ppm){
 if(ppm>30000)ppm=30000;
 if(ppm< -30000)ppm=-30000;
 s->ppm=ppm;s->q24=(int32_t)((int64_t)ppm*Q24/1000000);
}
static uint64_t scale(const RtTimeSync*s,uint64_t delta){
 return (delta*(uint32_t)(Q24+s->q24))>>24;
}
void rt_time_init(RtTimeSync*s,uint32_t counter){
 memset(s,0,sizeof *s);s->counter=counter;s->uncertainty_ppm=30000;
}
uint32_t rt_time_update(RtTimeSync*s,uint32_t counter){
 uint32_t d=counter-s->counter;s->counter=counter;s->raw+=d;
 uint64_t q=(uint64_t)d*(uint32_t)(Q24+s->q24)+s->fraction;
 s->mono+=q>>24;s->fraction=(uint32_t)q&(Q24-1);
 return (uint32_t)s->mono;
}
static void phase_reset(RtTimeSync*s){s->locked=s->phase_rate=false;s->hits=s->misses=0;s->epoch++;s->uncertainty_ppm=s->gps_rate?2000:30000;}
void rt_time_rebase(RtTimeSync*s,uint32_t counter,bool same_source){
 s->counter=counter;s->gps_anchor=false;s->utc_valid=false;phase_reset(s);
 if(!same_source){s->gps_rate=false;rate(s,0);s->uncertainty_ppm=30000;}
}
void rt_time_gps(RtTimeSync*s,uint32_t raw,uint32_t utc){
 if(utc>=DAY_MS)return;
 s->utc_ms=utc;s->utc_raw=raw;s->utc_valid=true;
 if(!s->gps_anchor){s->gps_raw=raw;s->gps_utc=utc;s->gps_anchor=true;return;}
 uint32_t dt=raw-s->gps_raw,du=(utc+DAY_MS-s->gps_utc)%DAY_MS;
 if(dt<60000000u)return;
 s->gps_raw=raw;s->gps_utc=utc;
 if(dt>180000000u||du<57000u||du>185000u)return;
 int64_t p=((int64_t)du*1000-dt)*1000000/dt;
 if(p< -30000||p>30000)return;
 if(!s->phase_rate||!rt_time_qualified(s)){
  int32_t proposed=s->gps_rate?(3*s->ppm+(int32_t)p)/4:(int32_t)p;
  if(abs32(proposed-s->ppm)>100){phase_reset(s);rate(s,proposed);}
  s->gps_rate=true;s->uncertainty_ppm=2000;
 }
}
bool rt_time_utc_ms(const RtTimeSync*s,uint32_t*out){
 uint32_t age=(uint32_t)s->raw-s->utc_raw;
 if(!out||!s->utc_valid||age>10000000u)return false;
 *out=(s->utc_ms+(uint32_t)(scale(s,age)/1000u))%DAY_MS;return true;
}
uint64_t rt_time_at(const RtTimeSync*s,uint64_t raw){
 if(raw>=s->raw)return s->mono+scale(s,raw-s->raw);
 uint64_t ago=scale(s,s->raw-raw);return ago>s->mono?0:s->mono-ago;
}
uint64_t rt_time_sample_raw(uint64_t capture,uint64_t base,int32_t start){
 /* 75 MHz / RT_ML_TIMER_DIV; conversion uses the actual ADC timer divisor.
  * sample zero is first trigger, one period after timer starts. */
 int64_t sample=(int64_t)base*65536+start;
 if(sample<0)return capture;
 return capture+(((uint64_t)sample+65536u)*(RT_ML_TIMER_DIV/3u)+819200u)/1638400u;
}
static int32_t wrap(int32_t x){x%=SLOT3;if(x>SLOT3/2)x-=SLOT3;if(x< -SLOT3/2)x+=SLOT3;return x;}
uint64_t rt_time_slot(const RtTimeSync*s,uint64_t mono,uint32_t*elapsed){
 int64_t t=(int64_t)(mono*3u)-s->phase3;
 if(t<0)t=0;
 if(elapsed)*elapsed=(uint32_t)(t%SLOT3)/3u;
 return (uint64_t)t/SLOT3;
}
uint64_t rt_time_packet_slot(const RtTimeSync*s,uint64_t mono){
 int64_t t=(int64_t)(mono*3u)-s->phase3-6000+SLOT3/2;
 return t<0?0:(uint64_t)t/SLOT3;
}
uint32_t rt_time_error(const RtTimeSync*s){
 if(!s->hits||s->raw<s->phase_last)return UINT32_MAX;
 uint64_t age=s->raw-s->phase_last;
 if(age>90000000u)return UINT32_MAX;
 return s->phase_error_us+(uint32_t)(age*s->uncertainty_ppm/1000000u);
}
bool rt_time_qualified(const RtTimeSync*s){return s->locked&&s->phase_rate&&rt_time_error(s)<=1500u;}
bool rt_time_phase(RtTimeSync*s,uint64_t raw){
 if(raw>s->raw||s->raw-raw>1000000u|| (s->hits&&raw<=s->phase_last))return false;
 uint64_t mono=rt_time_at(s,raw);
 uint64_t t3=mono*3u;
 int32_t observed=(int32_t)((t3+SLOT3-6000u)%SLOT3);
 if(s->hits&&(raw-s->phase_last)*s->uncertainty_ppm/1000000u>10000u)phase_reset(s);
 if(!s->hits){
  s->phase3=observed;s->phase_last=s->phase_ref=raw;
  s->phase_ref_slot=rt_time_packet_slot(s,mono);s->hits=1;s->phase_error_us=750;return false;
 }
 int32_t e=wrap(observed-s->phase3);
 if(abs32(e)>(s->locked?4500:24000)){
  if(++s->misses>=3)phase_reset(s);
  return false;
 }
 s->misses=0;s->phase_last=raw;
 /* Slew phase continuously; do not jump the slot number by wrapping phase3. */
 s->phase3+=e/(s->hits<4?s->hits+1:4);
 s->phase_error_us=(uint16_t)(500+abs32(e)/3);
 if(s->hits<255)s->hits++;
 uint64_t span=raw-s->phase_ref,slot=rt_time_packet_slot(s,mono);
 if(span>=15000000u&&slot>s->phase_ref_slot){
  uint64_t ds=slot-s->phase_ref_slot;
  if(span<=90000000u&&ds<=3500u){
   int64_t expect=(int64_t)(ds*80000u/3u);
   int64_t measured=(expect-(int64_t)span)*1000000/(int64_t)span;
   if(measured>=-30000&&measured<=30000&&abs32((int32_t)measured-s->ppm)<=3000){
    rate(s,s->phase_rate?(3*s->ppm+(int32_t)measured)/4:(int32_t)measured);
    s->phase_rate=true;s->uncertainty_ppm=250;
   }
  }
  s->phase_ref=raw;s->phase_ref_slot=slot;
 }
 if(s->hits>=4&&s->phase_rate&&!s->locked){s->locked=true;s->epoch++;}
 return s->locked;
}

