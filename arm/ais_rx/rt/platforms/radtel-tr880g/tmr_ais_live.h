#ifndef RT_TMR_AIS_LIVE_H
#define RT_TMR_AIS_LIVE_H
#include "ais_scheduler.h"
#include "ais_model.h"
#include "ais_mlse_packet.h"
#include "ais_fast.h"
#if RT_ML_SPS==4
#include "ais_dma_stream.h"
#define RT_AIS_FALLBACK_JOBS 8u
typedef struct {uint32_t start;uint16_t frac,correlation,wait;int8_t polarity;bool pending;} RtAisFallback;
#endif
#include "ais_smart.h"
#include "ais_dp.h"
#include "../../triple/ais_settings.h"
#if RT_ML_SPS==4
/* 26 DMA halves; >= full fallback window + prehistory + backlog. */
#define RT_AIS_RING 3328u
#else
#define RT_AIS_RING 4096u
#endif
#define RT_AIS_VISIBLE_TARGETS 6u
#define RT_AIS_NOISE_HISTORY 32u
typedef enum {RT_AIS_RAW=1,RT_AIS_DISC=2} RtAisProfile;
typedef enum {RT_AIS_LED_OFF,RT_AIS_LED_OK,RT_AIS_LED_CRC} RtAisLed;
typedef struct {uint32_t sample;uint8_t value;} RtAisNoisePoint;
typedef struct {
 TrAisSettings settings;
 /* Recorder exclusively borrows both large work areas after an RF gap.
  * Keep the target store and smart scheduler outside the overlay. */
 union {
  struct {
   union {RtMlPacketWork ml;RtAisView analysis;RtAisPlan plan;};
   uint8_t ring[RT_AIS_RING*3u/2u];
  };
  uint8_t record_mem[sizeof(RtMlPacketWork)+RT_AIS_RING*3u/2u];
 };
 RtAisStore store;
#if RT_ML_SPS==4
 uint16_t ring_offset; /* physical index corresponding to tail */
#endif
 RtAisNoisePoint noise[RT_AIS_NOISE_HISTORY];
 RtAisSchedule schedule;RtAisScheduleConfig config;
 RtAisRange range;
 RtAisSmart smart;
#if RT_ML_SPS==4
 RtAisDmaStream stream;
 RtAisFallback fallback[RT_AIS_FALLBACK_JOBS];
 uint32_t fast_queue_drop,rescue_timeout;
 bool economical,rescuing;
#else
 RtFastRx fast; /* archival 5 SPS */
#endif
 uint32_t fast_ok,fast_sync,fast_gates,fast_bad,fast_attempts,fast_rescued,fast_last_start,fast_last_end;
 uint32_t legacy_ok,fast_max_us,fast_samples;
 uint32_t search,fast_short_attempts,fast_short_ok;
 bool search_initialized,quick_tried;
 uint64_t fast_work_us; /* elapsed service incl. pump, not exclusive CPU time */
 bool fast_last_valid,fast_last_stamped;uint16_t fast_last_frac;
 /* Optional shared-RF appointment: stop scanning immediately on accepted target. */
 uint64_t fast_stop_slot;bool fast_stop_on_valid,fast_stop_predicted,fast_early_done;
 uint32_t samples,head,tail,scan,anchor,ready_at,epoch,last_block_ms;
 uint32_t frames[2],sql_ok,sql_bad,sql_skip,sql_unknown,crc_bad,gaps,lost_samples,overflow;
 uint32_t led_at,led_serial,now,decode_max_us,detail_mmsi,decode_abort;
 uint16_t frac,correlation;int8_t polarity;
 uint8_t noise_write,noise_have,fault_code,scale,page,list_count,list_top;
 bool pending,checked,protected,pressure,incomplete,capture,fault,tune_ok,tune_error,stats_page,cancel;
 RtAisLed led;
 void (*pump)(void *);void *pump_ctx;
} RtTmrAis;
typedef struct {void *ctx;bool (*tune)(void *,uint32_t);bool (*capture)(void *);void (*pause)(void *);} RtTmrAisIO;
/* The selection and the top visible row are independent. Clamp both
 * on a shrinking target list; never scroll when all rows fit. */
static inline unsigned rt_tmr_ais_list_selection(unsigned count,unsigned selected){
 return count?(selected<count?selected:count-1u):0u;
}
static inline unsigned rt_tmr_ais_list_top(unsigned count,unsigned selected,unsigned top){
 selected=rt_tmr_ais_list_selection(count,selected);
 unsigned max=count>RT_AIS_VISIBLE_TARGETS?count-RT_AIS_VISIBLE_TARGETS:0u;
 if(top>max)top=max;
 if(selected<top)top=selected;
 if(selected>=top+RT_AIS_VISIBLE_TARGETS)top=selected-RT_AIS_VISIBLE_TARGETS+1u;
 return top;
}
void rt_tmr_ais_enter(RtTmrAis *);
void rt_tmr_ais_leave(RtTmrAis *,const RtTmrAisIO *);
void rt_tmr_ais_settings(RtTmrAis *,const TrAisSettings *);
void rt_tmr_ais_sql(RtTmrAis *,unsigned);
void rt_tmr_ais_mode(RtTmrAis *,RtAisMode);
void rt_tmr_ais_step(RtTmrAis *,const RtTmrAisIO *,uint32_t);
void rt_tmr_ais_block(RtTmrAis *,const uint16_t *,unsigned,uint32_t);
void rt_tmr_ais_gap(RtTmrAis *);
void rt_tmr_ais_noise_read(RtTmrAis *,uint32_t,uint8_t);
void rt_tmr_ais_work(RtTmrAis *,uint32_t);
void rt_tmr_ais_work_shared(RtTmrAis *,uint32_t);
static inline bool rt_tmr_ais_busy(const RtTmrAis*a){
#if RT_ML_SPS==4
 return a->pending||a->protected||a->scan!=a->head;
#else
 return a->pending||a->protected||a->fast.lane[0].collect||a->fast.lane[1].collect;
#endif
}
#if RT_ML_SPS==4 && defined(RT_AIS_REPLAY_TEST)
/* Flush only real samples at a finite recording boundary. Never used to
 * extend an RF lease or manufacture samples in live operation. */
void rt_tmr_ais_finish(RtTmrAis*,uint32_t);
#endif
RtAisLed rt_tmr_ais_led(const RtTmrAis *,uint32_t);
bool rt_tmr_ais_gps(RtFix *,const char *,size_t,uint32_t);
static inline unsigned rt_tmr_ais_sql_noise(unsigned level){static const uint8_t v[]={127,78,76,74,70,66,61,56,50,42};return v[level<=9?level:9];}
static inline unsigned rt_tmr_ais_sql_delta(unsigned level){static const uint8_t v[]={0,2,3,4,7,12,18,24,30,128};return v[level<=9?level:9];}
bool rt_tmr_ais_sql_accept(unsigned,unsigned,unsigned,bool,unsigned);
#endif

