#ifndef RT_AIS_PREAMBLE_BLOCK_H
#define RT_AIS_PREAMBLE_BLOCK_H
#include "ais_preamble.h"
#if RT_ML_SPS != 4
#error "Experimental DMA block detector requires exactly four samples/symbol"
#endif
#define RT_PB_TRAIN 96u
#define RT_PB_FULL 129u
typedef struct {
 uint32_t next_train,peak,last_head,epoch_base;
 uint16_t peak_score;
 bool initialized,peak_valid,strict,quality;
 uint32_t positions,hints,waits,flag_absent,peaks,fits,quality_reject,confirmed,expired,gaps;
} RtPreBlock;
/* Pass the previous retained samples plus the newly completed DMA block
 * as one immutable view. base is the absolute index of sample(0).
 * A callback receives a candidate relative to that view, and its base.
 * final=true ends an RF epoch. Reset at retune/overrun/cancellation. */
typedef void (*RtPbEmit)(void*,uint32_t,const RtMlCandidate*);
void rt_pre_block_init(RtPreBlock*,bool strict,bool quality);
/* Earliest absolute sample index still needed by the detector. The
 * payload decoder/archive may require an older index. */
uint32_t rt_pre_block_retain_from(const RtPreBlock*);
bool rt_pre_block_push(RtPreBlock*,const RtMlInput*,uint32_t base,bool final,RtPbEmit,void*);
bool rt_pre_block_quality(const RtMlInput*,const RtMlCandidate*);
#endif
