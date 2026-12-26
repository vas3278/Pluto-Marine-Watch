#ifndef RT_AIS_PREAMBLE_H
#define RT_AIS_PREAMBLE_H
#include "ais_mlse.h"
/* The known training + opening flag; no assumptions about FCS or payload.
 * Candidate time is the first model symbol (8 ramp symbols preceding
 * the matched template), relative to the caller's immutable ADC window. */
typedef struct {
 int32_t start_q16;
 uint16_t correlation,coarse_score,sync_quality; /* per mille; coarse is squared */
 int16_t training,flag,continuation; /* signed per mille, relative to polarity */
 int16_t dc_q4; /* ADC baseline relative to 2048, Q4 */
 uint32_t gain_q10; /* unclipped magnitude, RSSE model units */
 uint32_t coarse_pos; /* matched-template index in input window */
 int8_t polarity;
 bool strong; /* priority, not a veto on weak coherent candidates */
} RtMlCandidate;
/* Shared exact coarse scorer. One transient cache per DMA push; no
 * second acquisition ring. minimum>1000 updates history without a dot. */
typedef struct {
 _Alignas(4) int16_t v[2u*(RT_ML_PRE_N+1u)];
 unsigned pos,offset;int32_t sum,xx,tt;bool valid;
 _Alignas(4) int16_t phase[8u*RT_ML_SPS];unsigned phase_offset;
#if RT_ML_SPS==4
 int32_t train_sum,train_xx;
#endif
} RtPreCoarse;
unsigned rt_pre_coarse_gated(RtPreCoarse*,const RtMlInput*,unsigned,unsigned,unsigned*);
unsigned rt_pre_coarse(RtPreCoarse*,const RtMlInput*,unsigned pos,unsigned minimum);
bool rt_pre_refine(const RtMlInput*,unsigned coarse_pos,unsigned coarse_score,RtMlCandidate*);
unsigned rt_ml_preamble(const RtMlInput*,unsigned pos,int*polarity);
bool rt_ml_next_range(const RtMlInput*,unsigned*cursor,unsigned search_limit,unsigned lookahead_limit,RtMlCandidate*);
bool rt_ml_next(const RtMlInput*,unsigned*cursor,unsigned limit,RtMlCandidate*);
#ifdef RT_PRE_PROFILE
typedef struct {uint64_t positions,rejected,exact,fits,low_peaks,tone_rejected,early_tone_rejected;} RtPreProfile;
extern RtPreProfile rt_pre_profile;
#endif
#endif
