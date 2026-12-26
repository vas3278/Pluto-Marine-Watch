#ifndef RT_AIS_DP_H
#define RT_AIS_DP_H
#include <stdbool.h>
#include <stdint.h>
#define RT_AIS_HORIZON 2250u
#define RT_AIS_PLAN_BYTES ((RT_AIS_HORIZON*2u+7u)/8u)
typedef struct {uint64_t slot;uint32_t epoch,generation;uint16_t horizon;uint8_t channel,valid;uint8_t decisions[RT_AIS_PLAN_BYTES];int32_t value[2];} RtAisPlan;
/* Integer expected packet reward plus exploration bonus in milli-packets.
 * Provider MUST read a frozen causal forecast; it is not an RF callback. */
typedef uint16_t (*RtAisReward)(void *,unsigned,uint64_t);
int rt_ais_dp(RtAisPlan *,uint64_t,uint32_t,uint32_t,unsigned,unsigned,uint16_t,RtAisReward,void *);
typedef struct {uint16_t offset,a,b;} RtAisRewardEvent;
/* Exact first action for sparse rewards, sorted unique offsets, zero
 * elsewhere. Whole runs of zero reward collapse to one recurrence. */
bool rt_ais_dp_sparse(RtAisPlan*,uint64_t,uint32_t,uint32_t,unsigned,unsigned,uint16_t,const RtAisRewardEvent*,unsigned);
/* Nearest action only, stale/missing plan => stay. AUX revoke is handled by
 * RF owner before this function. True means spend this entire slot tuning. */
bool rt_ais_dp_switch(const RtAisPlan *,uint64_t,uint32_t,uint32_t,unsigned,bool,bool,bool);
#endif

