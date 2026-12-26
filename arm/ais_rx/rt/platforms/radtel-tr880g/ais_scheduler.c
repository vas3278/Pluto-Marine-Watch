#include "ais_scheduler.h"
static RtAisScheduleOutput state(const RtAisSchedule*s,bool tune,bool reset){
 return (RtAisScheduleOutput){.phase=s->phase,.hz=s->channel?162025000u:161975000u,.epoch=s->epoch,.tune=tune,.listen=s->phase==RT_AIS_LISTEN,.reset_decoder=reset};
}
static RtAisScheduleOutput start(RtAisSchedule*s,unsigned ch,uint32_t now){
 s->channel=(uint8_t)ch;s->phase=RT_AIS_TUNE;s->since=now;s->epoch++;s->busy_seen=false;return state(s,true,true);
}
RtAisScheduleOutput rt_ais_schedule(RtAisSchedule*s,RtAisScheduleConfig c,RtAisScheduleInput i,uint32_t now){
 if(!i.enabled){bool changed=s->phase!=RT_AIS_STOP;s->phase=RT_AIS_STOP;s->busy_seen=false;return state(s,false,changed);}
 if(c.mode>RT_AIS_ALTERNATE||!c.dwell_ms||!c.timeout_ms||!c.max_frame_ms||c.settle_ms>=c.timeout_ms){s->phase=RT_AIS_FAULT;return state(s,false,true);}
 if(s->phase==RT_AIS_FAULT)return state(s,false,false);
 if(s->phase==RT_AIS_STOP||s->mode!=c.mode){s->mode=c.mode;return start(s,c.mode==RT_AIS_CH2,now);}
 if(s->phase==RT_AIS_TUNE){
  if((i.tune_epoch==s->epoch&&i.tune_error)||now-s->since>=c.timeout_ms){s->phase=RT_AIS_FAULT;return state(s,false,true);}
  if(i.tune_epoch==s->epoch&&i.tune_ok){s->phase=RT_AIS_SETTLE;s->since=now;}
  return state(s,false,false);
 }
 if(s->phase==RT_AIS_SETTLE){if(now-s->since>=c.settle_ms){s->phase=RT_AIS_LISTEN;s->since=now;return state(s,false,true);}return state(s,false,false);}
 if(i.frame_busy&&!s->busy_seen){s->frame_since=now;s->busy_seen=true;}
 if(!i.frame_busy)s->busy_seen=false;
 if(s->busy_seen&&now-s->frame_since>=c.max_frame_ms){
  if(c.mode==RT_AIS_ALTERNATE)return start(s,1u-s->channel,now);
  s->busy_seen=false;return state(s,false,true);
 }
 if(c.mode==RT_AIS_ALTERNATE&&!i.frame_busy&&now-s->since>=c.dwell_ms)return start(s,1u-s->channel,now);
 return state(s,false,false);
}
