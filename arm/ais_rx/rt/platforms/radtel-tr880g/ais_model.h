#ifndef RT_AIS_MODEL_H
#define RT_AIS_MODEL_H
#include "ais_decode.h"
enum { RT_AIS_ALARM=1,RT_AIS_XING=2,RT_AIS_CPA=4,RT_AIS_NEAR=8 };
#define RT_AIS_NONE 255u
typedef struct {uint32_t mmsi,first_ms,last_rx_ms;RtFix fix;char name[21];bool emergency,sog_valid,cog_valid;} RtAisRecord;
typedef struct {RtFix own;RtAisRecord records[RT_NAV_CAP];} RtAisStore;
bool rt_ais_ingest(RtAisStore *,const RtAisMessage *,uint32_t);
typedef struct {uint32_t mmsi,first_age_ms,distance_m;uint16_t bearing_cdeg,sog_ckn;float x,y,vx,vy,cpa_m,tcpa_min,xing_min;uint8_t flags,slot;bool stale,position,motion,sog_valid,bearing_valid;} RtAisRow;
typedef struct {float horizon_min,cross_delta_min,cross_cpa_m;} RtAisPolicy;
typedef struct {RtAisRow rows[RT_NAV_CAP];uint8_t count,order[RT_NAV_CAP],top[2],leaders[4];float own_vx,own_vy;bool own_motion,own_fix;} RtAisView;
enum {RT_AIS_RANGE_COUNT=9,RT_AIS_RANGE_AUTO=9,RT_AIS_RANGE_DEFAULT=3};
typedef struct {uint32_t down_since;uint8_t effective,down_to;} RtAisRange;
float rt_ais_range_nm(unsigned);
unsigned rt_ais_range_update(RtAisRange *,unsigned,const RtAisView *,uint32_t,bool *);
void rt_ais_analyze(const RtAisStore *,uint32_t,RtAisPolicy,RtAisView *);
float rt_ais_exit(float,float,float,float,float);
float rt_ais_horizon(const RtAisView *,float);
bool rt_ais_clip(float,float *,float *,float *,float *);
#endif


