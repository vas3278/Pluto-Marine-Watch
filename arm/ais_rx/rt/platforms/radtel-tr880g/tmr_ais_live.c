#include "tmr_ais_live.h"
#include <string.h>
#define WINDOW (612u*RT_ML_SPS)
#define SHORT_WINDOW (280u*RT_ML_SPS)
#define PRE ((64u*RT_ML_SPS+4u)/5u)
#define LOOK ((128u*RT_ML_SPS+4u)/5u)
#define FAST_KEEP (RT_ML_SPS==4?PRE:256u)
#define FAST_SEARCH (32u*RT_ML_SPS)
#define FAST_CHUNK 512u
_Static_assert(sizeof(RtFastRx)<=320u,"fast PHY state budget");
_Static_assert(FAST_KEEP+WINDOW+FAST_SEARCH+FAST_CHUNK<RT_AIS_RING,"fast ring budget");
#if RT_ML_SPS==4
_Static_assert(RT_AIS_RING%RT_AIS_DMA_BLOCK==0 && RT_AIS_RING>WINDOW+PRE+LOOK+4u*RT_AIS_DMA_BLOCK,"block ring budget");
#else
_Static_assert((RT_AIS_RING&(RT_AIS_RING-1))==0 && RT_AIS_RING>WINDOW+PRE+LOOK,"ring budget");
#endif
static bool earlier(uint32_t a,uint32_t b){return (int32_t)(a-b)<0;}
static void inc(uint32_t *p){if(*p!=UINT32_MAX)++*p;}
static void add(uint32_t *p,unsigned n){*p=UINT32_MAX-*p<n?UINT32_MAX:*p+n;}
static void reset_phy(RtTmrAis*a){
#if RT_ML_SPS==4
 rt_as_init(&a->stream);memset(a->fallback,0,sizeof a->fallback);a->ring_offset=0;
#else
 rt_fast_reset(&a->fast);
#endif
}
static void reset_epoch(RtTmrAis*a){
 a->samples=a->head=a->tail=a->scan=0;a->pending=a->checked=a->protected=a->pressure=false;a->incomplete=false;
 a->noise_write=a->noise_have=0;a->search_initialized=a->quick_tried=false;
 reset_phy(a);a->fast_last_valid=a->fast_last_stamped=false;a->fast_early_done=false;
}
static void discard_backlog(RtTmrAis*a){
 a->pending=a->checked=false;a->head=a->tail=a->scan=a->samples;
 a->pressure=false;a->noise_have=0;a->search_initialized=a->quick_tried=false;reset_phy(a);a->fast_last_valid=a->fast_last_stamped=false;inc(&a->gaps);
}
void rt_tmr_ais_enter(RtTmrAis*a){
 /* Keep the acquired vessel store and GPS fix across mode changes. */
 a->settings=tr_ais_defaults();rt_ais_smart_reset(&a->smart);a->schedule=(RtAisSchedule){0};
 a->config=(RtAisScheduleConfig){1000,12,100,180,RT_AIS_CH1};
 a->capture=a->fault=a->tune_ok=a->tune_error=a->stats_page=false;
 a->cancel=false;a->fault_code=0;if(!a->epoch){a->scale=RT_AIS_RANGE_AUTO;a->range=(RtAisRange){.effective=RT_AIS_RANGE_DEFAULT,.down_to=RT_AIS_RANGE_AUTO};}else a->range.down_to=RT_AIS_RANGE_AUTO;a->page=a->list_top=a->list_count=0;a->detail_mmsi=0;a->led=RT_AIS_LED_OFF;a->pump=0;a->pump_ctx=0;
 a->frames[0]=a->frames[1]=a->sql_ok=a->sql_bad=a->sql_skip=a->sql_unknown=a->crc_bad=a->gaps=a->lost_samples=a->overflow=a->decode_max_us=a->decode_abort=0;
 a->fast_ok=a->fast_sync=a->fast_gates=a->fast_bad=a->fast_attempts=a->fast_rescued=a->legacy_ok=a->fast_max_us=a->fast_samples=0;
#if RT_ML_SPS==4
 a->fast_queue_drop=a->rescue_timeout=0;a->rescuing=false;
#endif
 a->fast_work_us=0;a->fast_short_attempts=a->fast_short_ok=0;
 reset_epoch(a);
}
void rt_tmr_ais_leave(RtTmrAis*a,const RtTmrAisIO*io){io->pause(io->ctx);a->capture=false;a->schedule.phase=RT_AIS_STOP;a->led=RT_AIS_LED_OFF;reset_epoch(a);}
void rt_tmr_ais_settings(RtTmrAis*a,const TrAisSettings*s){if(!a->capture){
 a->settings=*s;a->settings.wide=true;if(a->settings.sql>9)a->settings.sql=3;
 if(a->settings.rx_mode>TR_AIS_RX_SMART)a->settings.rx_mode=TR_AIS_RX_SMART;
 if(a->settings.gain>TR_AIS_GAIN_24)a->settings.gain=TR_AIS_GAIN_DEFAULT;
 if(a->settings.range>TR_AIS_RANGE_AUTO)a->settings.range=TR_AIS_RANGE_AUTO;
 a->scale=a->settings.range;
 a->config.mode=a->settings.rx_mode==TR_AIS_RX_A?RT_AIS_CH1:a->settings.rx_mode==TR_AIS_RX_B?RT_AIS_CH2:RT_AIS_ALTERNATE;
}}
void rt_tmr_ais_mode(RtTmrAis*a,RtAisMode m){if(m<=RT_AIS_ALTERNATE)a->config.mode=m;}
void rt_tmr_ais_sql(RtTmrAis*a,unsigned level){if(level<=9&&level!=a->settings.sql){a->settings.sql=(uint8_t)level;a->sql_ok=a->sql_bad=a->sql_skip=a->sql_unknown=a->crc_bad=0;a->pending=false;}}
bool rt_tmr_ais_sql_accept(unsigned level,unsigned noise,unsigned bg,bool valid,unsigned corr){
 return !level||noise>127||noise<=rt_tmr_ais_sql_noise(level)||(valid&&bg>=noise&&bg-noise>=rt_tmr_ais_sql_delta(level))||(level<=3&&corr>=900);
}
void rt_tmr_ais_gap(RtTmrAis*a){inc(&a->gaps);reset_epoch(a);}
/* Offset-relative indexing avoids division and preserves correct mapping
 * when the absolute sample counter wraps at UINT32_MAX. */
static unsigned ring_index(const RtTmrAis*a,uint32_t pos){
#if RT_ML_SPS==4
 unsigned i=a->ring_offset+(pos-a->tail);
 return i>=RT_AIS_RING?i-RT_AIS_RING:i;
#else
 (void)a;return pos&(RT_AIS_RING-1u);
#endif
}
static void put(RtTmrAis*a,uint32_t pos,unsigned x){
 unsigned j=ring_index(a,pos),i=j/2u*3u;
 if(j&1){a->ring[i+1]=(uint8_t)((a->ring[i+1]&15u)|(x<<4));a->ring[i+2]=(uint8_t)(x>>4);}
 else{a->ring[i]=(uint8_t)x;a->ring[i+1]=(uint8_t)((a->ring[i+1]&240u)|(x>>8));}
}
static uint16_t get(const RtTmrAis*a,uint32_t pos){
 unsigned j=ring_index(a,pos),i=j/2u*3u;
 return (uint16_t)((j&1)?((unsigned)a->ring[i+1]>>4)|((unsigned)a->ring[i+2]<<4):a->ring[i]|((a->ring[i+1]&15u)<<8));
}
void rt_tmr_ais_block(RtTmrAis*a,const uint16_t*p,unsigned n,uint32_t now){
 if(!a->capture||a->fault||a->schedule.phase!=RT_AIS_LISTEN)return;
 a->last_block_ms=now;
 for(unsigned i=0;i<n;i++)if(p[i]>4095){inc(&a->gaps);a->pressure=true;return;}
 a->samples+=n;
 /* Never overwrite a protected decoder window, even while servicing DMA.
    Drop the incoming block if the decoder has exhausted the free ring. */
 if(a->pressure||n>RT_AIS_RING-(a->head-a->tail)){
  if(!a->pressure)inc(&a->overflow);
  a->pressure=true;add(&a->lost_samples,n);return;
 }
 for(unsigned i=0;i<n;i++)put(a,a->head++,p[i]);
}
void rt_tmr_ais_noise_read(RtTmrAis*a,uint32_t sample,uint8_t value){
 if(!a->capture||a->fault||a->pressure||value>127||sample-a->samples>511)return;
 a->noise[a->noise_write]=(RtAisNoisePoint){sample,value};a->noise_write=(a->noise_write+1)%RT_AIS_NOISE_HISTORY;
 if(a->noise_have<RT_AIS_NOISE_HISTORY)a->noise_have++;
}
static bool median(const RtTmrAis*a,int lo,int hi,unsigned min,unsigned*out){
 uint8_t v[RT_AIS_NOISE_HISTORY];unsigned n=0;
 for(unsigned i=0;i<a->noise_have;i++){
  int32_t d=(int32_t)(a->noise[i].sample-a->anchor);if(d<lo||d>=hi)continue;
  unsigned j=n++;while(j&&v[j-1]>a->noise[i].value){v[j]=v[j-1];j--;}v[j]=a->noise[i].value;
 }
 if(n<min)return false;
 *out=(v[(n-1)/2]+v[n/2])/2;return true;
}
typedef struct {RtTmrAis*a;uint32_t base;unsigned calls;} Input;
static uint16_t sample(void*ctx,unsigned i){
 Input*s=ctx;
 if(s->a->pump&&!(++s->calls&127u))s->a->pump(s->a->pump_ctx);
 return get(s->a,s->base+i);
}
static void input_service(void*ctx){Input*s=ctx;if(s->a->pump)s->a->pump(s->a->pump_ctx);}
static bool input_cancel(void*ctx){Input*s=ctx;return s->a->cancel||s->a->fault||s->a->pressure;}
#if RT_ML_SPS==5
static void trim(RtTmrAis*a){
 uint32_t limit=a->pending?a->anchor:a->scan;
 if(limit-a->tail>PRE)a->tail=limit-PRE;
}
#endif
RtAisLed rt_tmr_ais_led(const RtTmrAis*a,uint32_t now){return a->led!=RT_AIS_LED_OFF&&now-a->led_at<120u?a->led:RT_AIS_LED_OFF;}
static void pulse(RtTmrAis*a,RtAisLed led){a->led=led;a->led_at=a->now;a->led_serial++;}
#ifdef RT_AIS_REPLAY_TEST
/* Host-only observation at the actual CRC-valid admission point. */
extern void rt_ais_replay_accepted(const uint8_t *,unsigned);
#define REPLAY_ACCEPT(raw,bytes) rt_ais_replay_accepted(raw,bytes)
#else
#define REPLAY_ACCEPT(raw,bytes) ((void)0)
#endif
static void accept(RtTmrAis*a,const uint8_t*raw,unsigned bytes,uint32_t base,int32_t start,uint32_t now){
 REPLAY_ACCEPT(raw,bytes);
 rt_ais_smart_packet(&a->smart,a->schedule.channel,raw,bytes,base,start);
 inc(&a->sql_ok);inc(&a->frames[a->schedule.channel]);pulse(a,RT_AIS_LED_OK);
 RtAisMessage m;if(rt_ais_frame(raw,bytes,now,&m)>0)(void)rt_ais_ingest(&a->store,&m,now);
}
#if RT_ML_SPS==5
void rt_tmr_ais_work(RtTmrAis*a,uint32_t now){
 if(!a->capture||a->fault||a->schedule.phase!=RT_AIS_LISTEN)return;
 a->now=now;
 if(a->pressure){discard_backlog(a);return;}
 if(!a->pending){
  if(a->head-a->scan<RT_ML_PRE_N+LOOK+2u)return;
  Input s={a,a->tail,0};RtMlInput in={.sample=sample,.ctx=&s,.count=a->head-a->tail,.cancel=input_cancel,.service=input_service};
  unsigned pos=a->scan-a->tail,limit=in.count-RT_ML_PRE_N-LOOK;
  RtMlCandidate c;
  a->protected=true;
  bool found=rt_ml_next_range(&in,&pos,limit,in.count-RT_ML_PRE_N,&c);
  a->protected=false;a->scan=s.base+pos;
  if(a->cancel||a->fault){a->pending=false;return;}
  if(a->pressure){discard_backlog(a);return;}
  if(!found){trim(a);return;}
  int32_t whole=c.start_q16/65536,frac=c.start_q16%65536;
  if(frac<0){whole--;frac+=65536;}
  if(whole<0){a->anchor=s.base;a->frac=0;}else{a->anchor=s.base+(uint32_t)whole;a->frac=(uint16_t)frac;}
  a->correlation=c.correlation;a->polarity=c.polarity;a->pending=true;a->checked=false;
  a->ready_at=a->anchor+WINDOW;trim(a);
 }
 if(!a->checked&&a->head-a->anchor>=RT_ML_MS_SAMPLES(11)){
  unsigned n,bg=0;a->checked=true;
  if(a->settings.sql){
   if(!median(a,RT_ML_MS_SAMPLES(3),RT_ML_MS_SAMPLES(11),3,&n))inc(&a->sql_unknown);
   else {bool valid=median(a,-(int)RT_ML_MS_SAMPLES(10),-(int)RT_ML_MS_SAMPLES(2),2,&bg);if(!rt_tmr_ais_sql_accept(a->settings.sql,n,bg,valid,a->correlation)){
    inc(&a->sql_skip);a->pending=false;trim(a);return;
   }}
  }
 }
 if(earlier(a->head,a->ready_at))return;
 Input s={a,a->tail,0};RtMlInput in={.sample=sample,.ctx=&s,.count=a->ready_at-a->tail,.cancel=input_cancel,.service=input_service};
 int32_t st=(int32_t)((a->anchor-a->tail)*65536u+a->frac);
 RtMlPacket out={0};a->protected=true;
 bool ok=rt_ml_packet(&a->ml,&in,st,a->polarity,&out);
 a->protected=false;a->pending=false;
 if(a->cancel||a->fault)return;
 if(ok){
  inc(&a->legacy_ok);accept(a,out.raw,out.bytes,s.base,out.start_q16,now);
 }else{
  inc(&a->sql_bad);
  if(out.fcs_bad){inc(&a->crc_bad);pulse(a,RT_AIS_LED_CRC);}
 }
 if(a->pressure)discard_backlog(a);else trim(a);
}
/* Shared RX: independent hard and correlation cursors. A periodicity
 * hint is diagnostic, not ownership of a future decoder window. */
#endif
static bool near(uint32_t a,uint32_t b,unsigned d){return a-b<=d||b-a<=d;}
#if RT_ML_SPS==5
static void trim_fast(RtTmrAis*a){
 uint32_t keep=earlier(a->search,a->scan)?a->search:a->scan;
 if(a->pending&&earlier(a->anchor,keep))keep=a->anchor;
 if(keep-a->tail>FAST_KEEP)a->tail=keep-FAST_KEEP;
}
#endif
/* Only stop on a newly accepted frame of the requested slot. Never use a
 * clipped timestamp to declare a later appointment fulfilled. */
static bool fast_stop(RtTmrAis*a,uint32_t start,uint16_t frac,bool stamp){
 if(!a->fast_stop_on_valid)return false;
 if(!a->fast_stop_predicted)return true;
 if(!stamp||!a->smart.capture_valid||!a->smart.time)return false;
 uint64_t raw=rt_time_sample_raw(a->smart.capture_us,start,frac);
 return rt_time_packet_slot(a->smart.time,rt_time_at(a->smart.time,raw))==a->fast_stop_slot;
}
static bool fast_sql_at(RtTmrAis*a,uint32_t anchor,unsigned corr){
 if(!a->settings.sql)return true;
 uint32_t save=a->anchor;a->anchor=anchor;unsigned n,bg=0;
 bool ok=true;
 if(!median(a,RT_ML_MS_SAMPLES(3),RT_ML_MS_SAMPLES(11),3,&n))inc(&a->sql_unknown);
 else{bool valid=median(a,-(int)RT_ML_MS_SAMPLES(10),-(int)RT_ML_MS_SAMPLES(2),2,&bg);ok=rt_tmr_ais_sql_accept(a->settings.sql,n,bg,valid,corr);}
 a->anchor=save;if(!ok)inc(&a->sql_skip);return ok;
}
#if RT_ML_SPS==5
void rt_tmr_ais_work_shared(RtTmrAis*a,uint32_t now){
 if(!a->capture||a->fault||a->schedule.phase!=RT_AIS_LISTEN||a->cancel||a->fast_early_done)return;
 a->now=now;
 if(a->pressure){discard_backlog(a);return;}
 if(!a->search_initialized){a->search=a->tail;a->search_initialized=true;}
 uint32_t begin=a->scan,end=a->head;
 if(end-a->scan>FAST_CHUNK)end=a->scan+FAST_CHUNK;
 a->protected=true;
#if RT_ML_SPS==5
 while(a->scan!=end){
  if(!(a->scan&63u)&&a->pump)a->pump(a->pump_ctx);
  if(a->cancel||a->fault||a->pressure)break;
  uint32_t pos=a->scan++;RtFastFrame frame;
  unsigned v=rt_fast_sample(&a->fast,get(a,pos),pos,&frame);
  if(v&RT_FAST_GATE)inc(&a->fast_gates);
  if(v&RT_FAST_SYNC)inc(&a->fast_sync);
  if(v&RT_FAST_BAD)inc(&a->fast_bad);
  if(v&RT_FAST_VALID){
   if(a->pump)a->pump(a->pump_ctx);
   if(a->cancel||a->fault||a->pressure)break;
   bool same=a->pending&&near(frame.start,a->anchor,4u*RT_ML_SPS);
   bool stamp=frame.start-a->tail<=a->scan-a->tail;
   unsigned corr=0;
   if(stamp&&a->settings.sql&&a->settings.sql<=3){
    /* Optional narrow correlation check, not an idle full-window scan.
       Legacy threshold is in correlation*1000; this is squared. */
    Input k={a,a->tail,0};RtMlInput in={.sample=sample,.ctx=&k,.count=a->head-a->tail};
    unsigned center=frame.start-a->tail+40u;
    for(int j=-10;j<=10&&!a->cancel&&!a->pressure;j+=2){
     unsigned q=rt_ml_preamble(&in,(unsigned)((int)center+j),0);
     if(q>=810u){corr=900u;break;}
    }
   }
   if(a->cancel||a->fault||a->pressure)break;
   if(fast_sql_at(a,frame.start,corr)){
    if(!a->fast_last_valid||!near(frame.start,a->fast_last_start,20u)){
     /* FCS is established even if the beginning was clipped. Only
        properly timestamped frames may influence SMART time/slots. */
     if(stamp)accept(a,frame.raw,frame.bytes,frame.start,0,now);
     else{REPLAY_ACCEPT(frame.raw,frame.bytes);inc(&a->sql_ok);inc(&a->frames[a->schedule.channel]);pulse(a,RT_AIS_LED_OK);
      RtAisMessage m;if(rt_ais_frame(frame.raw,frame.bytes,now,&m)>0)(void)rt_ais_ingest(&a->store,&m,now);}
     inc(&a->fast_ok);
     if(fast_stop(a,frame.start,0,stamp))a->fast_early_done=true;
     if(same)a->pending=false;
     a->fast_last_start=frame.start;a->fast_last_end=frame.end;a->fast_last_valid=true;a->fast_last_stamped=stamp;a->fast_last_frac=0;
    }
   }
  }
  if(a->fast_early_done)break;
 }
#else
 if(a->pump)a->pump(a->pump_ctx);
 if(!a->cancel&&!a->fault&&!a->pressure)a->scan=end;
#endif
 add(&a->fast_samples,a->scan-begin);a->protected=false;
 if(a->cancel||a->fault||a->fast_early_done)return;
 if(a->pressure){discard_backlog(a);return;}
 trim_fast(a);
 /* Find a confirmed preamble as soon as enough samples exist. Keep
    the exact same normalized correlator as exclusive AIS. */
 if(!a->pending){
  if(a->head-a->search<RT_ML_PRE_N+LOOK+2u){trim_fast(a);return;}
  Input s={a,a->tail,0};RtMlInput in={.sample=sample,.ctx=&s,.count=a->head-a->tail,.cancel=input_cancel,.service=input_service,.coarse_phase=true,.pre_fast=true};
  unsigned pos=a->search-a->tail,limit=in.count-RT_ML_PRE_N-LOOK;
  RtMlCandidate c={0};
  a->protected=true;
  bool found=rt_ml_next_range(&in,&pos,limit,in.count-RT_ML_PRE_N,&c);
  a->protected=false;a->search=s.base+pos;
  if(a->cancel||a->fault)return;
  if(a->pressure){discard_backlog(a);return;}
  if(!found){trim_fast(a);return;}
  int32_t whole=c.start_q16/65536,frac=c.start_q16%65536;
  if(frac<0){whole--;frac+=65536;}
  if(whole<0){a->anchor=s.base;a->frac=0;}else{a->anchor=s.base+(uint32_t)whole;a->frac=(uint16_t)frac;}
  if(a->fast_last_valid&&near(a->anchor,a->fast_last_start,4u*RT_ML_SPS)){trim_fast(a);return;}
  a->polarity=c.polarity;a->correlation=c.correlation;
  a->pending=true;a->checked=false;a->quick_tried=false;a->ready_at=a->anchor+WINDOW;
 }
 bool full=!earlier(a->head,a->ready_at);
 bool short_ready=a->head-a->anchor>=SHORT_WINDOW;
 if(!full&&(!short_ready||a->quick_tried)){trim_fast(a);return;}
 if(!a->checked){
  a->checked=true;
  if(!fast_sql_at(a,a->anchor,a->correlation)){a->pending=false;trim_fast(a);return;}
 }
 uint32_t end_at=full?a->ready_at:a->anchor+SHORT_WINDOW;
 Input s={a,a->tail,0};RtMlInput in={.sample=sample,.ctx=&s,.count=end_at-a->tail,.cancel=input_cancel,.service=input_service};
 int32_t st=(int32_t)((a->anchor-a->tail)*65536u+a->frac);
 RtMlPacket out={0};a->protected=true;
 if(full)inc(&a->fast_attempts);else{inc(&a->fast_short_attempts);a->quick_tried=true;}
 bool ok=full?rt_ml_packet(&a->ml,&in,st,a->polarity,&out):rt_ml_packet_quick(&a->ml,&in,st,a->polarity,1,&out);
 a->protected=false;
 if(a->cancel||a->fault){a->pending=false;return;}
 if(a->pressure){discard_backlog(a);return;}
 if(ok){
  int32_t whole=out.start_q16/65536,frac=out.start_q16%65536;
  if(frac<0){whole--;frac+=65536;}
  uint32_t start=s.base+(uint32_t)whole;
  if(!a->fast_last_valid||!near(start,a->fast_last_start,4u*RT_ML_SPS)){
   accept(a,out.raw,out.bytes,s.base,out.start_q16,now);inc(&a->fast_rescued);
   if(!full)inc(&a->fast_short_ok);
   a->fast_last_start=start;a->fast_last_end=a->scan;a->fast_last_valid=true;
   a->fast_last_stamped=out.start_q16>=0;a->fast_last_frac=(uint16_t)frac;
   if(fast_stop(a,start,a->fast_last_frac,a->fast_last_stamped))a->fast_early_done=true;
  }
  a->pending=false;
 }else if(full){
  a->pending=false;inc(&a->sql_bad);
  if(out.fcs_bad){inc(&a->crc_bad);pulse(a,RT_AIS_LED_CRC);}
 }
 /* An unsuccessful short prefix is not a CRC failure: longer packets
    still arrive. The same candidate gets the full decoder once. */
 trim_fast(a);
}
#else
/* Same packed PA5 ring for both receive modes. A failed lane pins its
 * original samples; FCS-valid lanes do not enter the expensive decoder. */
static bool seen(const RtTmrAis*a,uint32_t start){
 return a->fast_last_valid&&near(start,a->fast_last_start,4u*RT_ML_SPS);
}
static uint32_t clipped(const RtTmrAis*a,uint32_t start){
 return earlier(start,a->stream.epoch_base)?a->stream.epoch_base:start;
}
static void admit(RtTmrAis*a,const uint8_t*raw,unsigned bytes,uint32_t start,uint16_t frac,bool rescued){
 if(seen(a,start)||a->cancel||a->fault||a->pressure)return;
#ifdef PMW_AIS_TIMESTAMP_HOOK
 extern void pmw_rt_accepted_at(const uint8_t*,unsigned,uint32_t);
 pmw_rt_accepted_at(raw,bytes,start);
#endif
 bool stamp=!earlier(start,a->stream.epoch_base);
 if(stamp)accept(a,raw,bytes,start,frac,a->now);
 else{
  REPLAY_ACCEPT(raw,bytes);inc(&a->sql_ok);inc(&a->frames[a->schedule.channel]);pulse(a,RT_AIS_LED_OK);
  RtAisMessage m;if(rt_ais_frame(raw,bytes,a->now,&m)>0)(void)rt_ais_ingest(&a->store,&m,a->now);
 }
 if(rescued){inc(&a->fast_rescued);inc(&a->legacy_ok);}else inc(&a->fast_ok);
 a->fast_last_start=start;a->fast_last_frac=frac;a->fast_last_end=a->scan;
 a->fast_last_valid=true;a->fast_last_stamped=stamp;
 if(fast_stop(a,start,frac,stamp))a->fast_early_done=true;
 for(unsigned i=0;i<RT_AIS_FALLBACK_JOBS;i++)
  if(a->fallback[i].pending&&near(start,a->fallback[i].start,4u*RT_ML_SPS))a->fallback[i].pending=false;
}
static void stream_event(void*ctx,const RtPayloadStream*r){
 RtTmrAis*a=ctx;
 if(a->cancel||a->fault||a->pressure)return;
 if(r->status==RT_PS_VALID){
  if(!seen(a,r->start_sample)&&fast_sql_at(a,clipped(a,r->start_sample),r->correlation))
   admit(a,r->raw,r->bytes,r->start_sample,r->start_frac,false);
  return;
 }
 inc(&a->fast_bad);
 if(r->status==RT_PS_GAP||r->status==RT_PS_CANCELED||seen(a,r->start_sample))return;
 /* In shared mode spend the slow budget on complete CRC failures, or
    candidates displaced by a full lane table; mode 2 retains all retries. */
 if(a->economical&&r->status!=RT_PS_BAD_FCS&&r->status!=RT_PS_BUSY)return;
 for(unsigned i=0;i<RT_AIS_FALLBACK_JOBS;i++)
  if(a->fallback[i].pending&&near(r->start_sample,a->fallback[i].start,4u*RT_ML_SPS))return;
 for(unsigned i=0;i<RT_AIS_FALLBACK_JOBS;i++)if(!a->fallback[i].pending){
  a->fallback[i]=(RtAisFallback){.start=r->start_sample,.frac=r->start_frac,.correlation=r->correlation,.wait=r->status==RT_PS_BAD_FCS?1120u:2440u,.polarity=r->polarity,.pending=true};return;
 }
 inc(&a->fast_queue_drop);
}
static void block_trim(RtTmrAis*a){
 uint32_t keep=rt_as_retain_from(&a->stream);
 a->pending=false;
 for(unsigned i=0;i<RT_AS_LANES;i++)a->pending|=a->stream.lane[i].status==RT_PS_ACTIVE;
 for(unsigned i=0;i<RT_AIS_FALLBACK_JOBS;i++)if(a->fallback[i].pending){
  uint32_t pos=clipped(a,a->fallback[i].start);
  if(earlier(pos,keep))keep=pos;
  a->pending=true;
 }
 if(!earlier(keep,a->tail)&&keep-a->tail>PRE){
  uint32_t tail=keep-PRE;unsigned off=a->ring_offset+(tail-a->tail);
  a->ring_offset=(uint16_t)(off>=RT_AIS_RING?off-RT_AIS_RING:off);a->tail=tail;
 }
}
static bool rescue(RtTmrAis*a,bool final){
 unsigned j=RT_AIS_FALLBACK_JOBS;
 for(unsigned i=0;i<RT_AIS_FALLBACK_JOBS;i++)if(a->fallback[i].pending){
  uint32_t pos=clipped(a,a->fallback[i].start);
  if((final||a->scan-pos>=a->fallback[i].wait)&&(j==RT_AIS_FALLBACK_JOBS||earlier(a->fallback[i].start,a->fallback[j].start)))j=i;
 }
 if(j==RT_AIS_FALLBACK_JOBS)return false;
 RtAisFallback f=a->fallback[j];a->fallback[j].pending=false;
 if(seen(a,f.start)||!fast_sql_at(a,clipped(a,f.start),f.correlation))return true;
 Input s={a,a->tail,0};
 int64_t st=(int64_t)(int32_t)(f.start-s.base)*65536+f.frac;
 if(st< -40LL*65536||st>INT32_MAX){inc(&a->fast_queue_drop);return true;}
 RtMlInput in={.sample=sample,.ctx=&s,.count=a->scan-a->tail,.cancel=input_cancel,.service=input_service};
 RtMlPacket out={0};inc(&a->fast_attempts);a->protected=true;
 a->rescuing=true;
 bool ok=rt_ml_packet_budget(&a->ml,&in,(int32_t)st,f.polarity,a->economical,&out);
 a->rescuing=false;
 a->protected=false;
 if(a->fault||a->cancel||a->pressure)return true;
 if(ok){
  int32_t w=out.start_q16/65536,q=out.start_q16%65536;if(q<0){w--;q+=65536;}
  admit(a,out.raw,out.bytes,s.base+(uint32_t)w,(uint16_t)q,true);
 }else{
  inc(&a->sql_bad);
  if(out.fcs_bad){inc(&a->crc_bad);pulse(a,RT_AIS_LED_CRC);}
 }
 return true;
}
static void block_work(RtTmrAis*a,uint32_t now,bool final){
 if(!a->capture||a->fault||a->schedule.phase!=RT_AIS_LISTEN||a->cancel||a->fast_early_done)return;
 a->now=now;
 if(a->pressure){discard_backlog(a);return;}
 uint32_t end=a->head;
 if(!final&&end-a->scan>RT_AIS_DMA_BLOCK)end=a->scan+RT_AIS_DMA_BLOCK;
 if(end!=a->scan||final){
  Input s={a,a->tail,0};
  RtMlInput in={.sample=sample,.ctx=&s,.count=end-a->tail,.cancel=input_cancel,.service=input_service,.coarse_phase=true,.pre_fast=true};
  uint32_t old=a->stream.candidates,start=a->scan;
  a->protected=true;a->scan=end;
  bool ok=rt_as_push(&a->stream,&in,s.base,final,stream_event,a);
  a->protected=false;add(&a->fast_samples,end-start);add(&a->fast_sync,a->stream.candidates-old);
  if(a->pressure){discard_backlog(a);return;}
  if(!ok||a->cancel||a->fault)return;
 }
 if(!a->fast_early_done){
  do {bool worked=rescue(a,final);if(!worked)break;} while(final&&!a->cancel&&!a->fault&&!a->pressure);
 }
 if(a->pressure)discard_backlog(a);else block_trim(a);
}
void rt_tmr_ais_work(RtTmrAis*a,uint32_t now){a->economical=false;block_work(a,now,false); }
void rt_tmr_ais_work_shared(RtTmrAis*a,uint32_t now){a->economical=true;block_work(a,now,false); }
#ifdef RT_AIS_REPLAY_TEST
void rt_tmr_ais_finish(RtTmrAis*a,uint32_t now){block_work(a,now,true);}
#endif
#endif
void rt_tmr_ais_step(RtTmrAis*a,const RtTmrAisIO*io,uint32_t now){
 if(a->fault)return;
 RtAisScheduleOutput o=rt_ais_schedule(&a->schedule,a->config,(RtAisScheduleInput){
  .enabled=true,.tune_ok=a->tune_ok,.tune_error=a->tune_error,
  .tune_epoch=a->epoch,.frame_busy=rt_tmr_ais_busy(a)},now);
 if(o.reset_decoder){
  if(a->capture&&!o.tune&&o.listen){io->pause(io->ctx);a->capture=false;inc(&a->gaps);}
  reset_epoch(a);
 }
 if(o.tune){io->pause(io->ctx);a->capture=false;a->epoch=o.epoch;a->tune_ok=io->tune(io->ctx,o.hz);a->tune_error=!a->tune_ok;}
 if(o.phase==RT_AIS_FAULT){io->pause(io->ctx);a->capture=false;a->fault=true;a->fault_code=3;return;}
 if(o.listen&&!a->capture){
  a->capture=io->capture(io->ctx);a->last_block_ms=now;
  if(!a->capture){a->fault=true;a->fault_code=4;}
 }
 if(a->capture&&now-a->last_block_ms>100u){io->pause(io->ctx);a->capture=false;a->fault=true;a->fault_code=5;}
}
/* RMC from checksum-verified NMEA callback. No floating conversion or locale. */
static bool decimal(const char*s,unsigned*whole,unsigned*frac,unsigned*scale){
 if(!s||*s<'0'||*s>'9')return false;
 unsigned w=0,f=0,k=1;
 while(*s>='0'&&*s<='9'){if(w>1000000)return false;w=w*10+(unsigned)(*s++-'0');}
 if(*s=='.'){s++;while(*s>='0'&&*s<='9'){if(k<10000000u){f=f*10+(unsigned)(*s-'0');k*=10;}s++;}}
 if(*s)return false;
 *whole=w;*frac=f;*scale=k;return true;
}
static bool coordinate(const char*s,const char*h,bool lon,int32_t*out){
 unsigned w,f,k;if(!decimal(s,&w,&f,&k)||strlen(h)!=1)return false;
 unsigned d=w/100,m=w%100;if(d>(lon?180u:90u)||m>=60)return false;
 uint64_t q=(uint64_t)d*10000000u+((uint64_t)m*10000000u+(uint64_t)f*10000000u/k)/60u;
 if(q>(lon?1800000000u:900000000u))return false;
 if(*h==(lon?'W':'S'))*out=-(int32_t)q;
 else if(*h==(lon?'E':'N'))*out=(int32_t)q;else return false;
 return true;
}
bool rt_tmr_ais_gps(RtFix*f,const char*s,size_t n,uint32_t now){
 if(n<8||n>=96||s[0]!='$'||memcmp(s+3,"RMC,",4))return false;
 char b[96];memcpy(b,s,n);b[n]=0;char *v[10]={b};unsigned fields=1;
 for(unsigned i=0;i<n;i++){if(b[i]=='*'){b[i]=0;break;}if(b[i]==','){b[i]=0;if(fields<10)v[fields++]=b+i+1;}}
 if(fields<9||strcmp(v[2],"A")){f->valid=false;f->motion_valid=false;return true;}
 RtFix t={.ms=now};
 if(!coordinate(v[3],v[4],false,&t.lat_e7)||!coordinate(v[5],v[6],true,&t.lon_e7)){f->valid=false;f->motion_valid=false;return true;}
 t.valid=true;unsigned w,p,k;
 if(decimal(v[7],&w,&p,&k)&&w<=102&&decimal(v[8],&w,&p,&k)&&w<360){
  t.cog_cdeg=(uint16_t)(w*100u+(uint64_t)p*100u/k);
  decimal(v[7],&w,&p,&k);t.sog_ckn=(uint16_t)(w*100u+(uint64_t)p*100u/k);t.motion_valid=true;
 }
 *f=t;return true;
}

