#ifndef RT_AIS_SMART_H
#define RT_AIS_SMART_H
#include <stdbool.h>
#include <stdint.h>
#include "time_sync.h"
/* Small sparse reservations, two quotas. No heap and no full slot map. */
#define RT_AIS_SMART_PER_CH 10u
typedef struct {uint32_t slot,mmsi;uint8_t repeats;} RtAisReservation;
typedef struct {
 RtAisReservation map[2][RT_AIS_SMART_PER_CH];
 RtTimeSync *time;
 uint64_t capture_us,tune_us,lock_us,retry_us;
 uint32_t generation,phase_epoch;
 uint16_t worst_ready_us;
 uint8_t ready_mask;
 bool capture_valid,tune_pending,locked,active,rf_slow;
} RtAisSmart;
void rt_ais_smart_reset(RtAisSmart*);
void rt_ais_smart_bind(RtAisSmart*,RtTimeSync*);
void rt_ais_smart_quality(RtAisSmart*);
uint64_t rt_ais_smart_clock(RtAisSmart*,uint32_t);
void rt_ais_smart_tune(RtAisSmart*,uint32_t);
void rt_ais_smart_ready(RtAisSmart*,unsigned,uint32_t); /* RF ready, before intentional slot wait */
void rt_ais_smart_capture(RtAisSmart*,unsigned,uint32_t);
void rt_ais_smart_packet(RtAisSmart*,unsigned,const uint8_t*,unsigned,uint32_t,int32_t);
uint64_t rt_ais_smart_slot(const RtAisSmart*,uint64_t,uint32_t*);
#endif
