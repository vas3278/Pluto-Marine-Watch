#ifndef RT_TIME_SYNC_H
#define RT_TIME_SYNC_H
#include <stdint.h>
#include <stdbool.h>
/* Timer is nominal 1 MHz. UTC labels are coarse NMEA, not PPS.
 * Never set monotonic time from a calendar sentence. */
typedef struct {
 uint64_t raw,mono,phase_last,phase_ref,phase_ref_slot;
 uint32_t counter,fraction,gps_raw,gps_utc,utc_raw,utc_ms,epoch;
 int32_t ppm,q24,phase3;
 uint16_t uncertainty_ppm,phase_error_us;
 uint8_t hits,misses;
 bool gps_anchor,gps_rate,utc_valid,phase_rate,locked;
} RtTimeSync;
void rt_time_init(RtTimeSync*,uint32_t);
uint32_t rt_time_update(RtTimeSync*,uint32_t);
void rt_time_rebase(RtTimeSync*,uint32_t,bool);
void rt_time_gps(RtTimeSync*,uint32_t,uint32_t);
bool rt_time_utc_ms(const RtTimeSync*,uint32_t*);
uint64_t rt_time_at(const RtTimeSync*,uint64_t);
uint64_t rt_time_packet_slot(const RtTimeSync*,uint64_t);
uint64_t rt_time_slot(const RtTimeSync*,uint64_t,uint32_t*);
bool rt_time_phase(RtTimeSync*,uint64_t);
bool rt_time_qualified(const RtTimeSync*);
uint32_t rt_time_error(const RtTimeSync*);
uint64_t rt_time_sample_raw(uint64_t,uint64_t,int32_t);
#endif
