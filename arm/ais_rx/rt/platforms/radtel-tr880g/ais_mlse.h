#ifndef RT_AIS_MLSE_H
#define RT_AIS_MLSE_H
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
/* Frozen 7-symbol waveform model. The same 64-state trellis is used for
 * hard decisions, soft expectations and packet-structure constraints.
 * Costs are normalized per time step, Q7; 0xffff denotes unreachable. */
#include "ais_rate.h"
#define RT_ML_MAX 600u
#define RT_ML_STATES 64u
#define RT_ML_BRANCHES 128u
#define RT_ML_DEPTH 6u
#define RT_ML_LEAF 10u
#define RT_ML_HD 226u
#define RT_ML_TRACE_BYTES ((RT_ML_HD+3u)/4u)
typedef void (*RtMlMetric)(void *,unsigned,uint16_t [RT_ML_BRANCHES]);
typedef void (*RtMlExpectation)(void *,unsigned,const int16_t [RT_ML_SPS],const uint16_t [RT_ML_SPS]);
#define RT_RS_STATES 8u
#define RT_RS_BLOCK 16u
#define RT_RS_CHECKPOINTS ((RT_ML_MAX+RT_RS_BLOCK-1u)/RT_RS_BLOCK+1u)
typedef struct {uint16_t cost[RT_RS_STATES];uint8_t hist[RT_RS_STATES];} RtRsRow;
typedef struct {int32_t hi[8],lo[8];} RtRsProjection;
typedef struct {RtRsRow cp[RT_RS_CHECKPOINTS],rows[RT_RS_BLOCK+1u];RtRsProjection projection[RT_RS_BLOCK];} RtRsScratch;
_Static_assert(sizeof(RtRsScratch)<=2400u,"reduced-state checkpoints exceed fit overlay");
typedef struct {uint16_t cost[RT_ML_HD];uint8_t stuff[RT_ML_HD];} RtMlHdRow;
/* Three centered box filters (7,7,8 half widths) and a 22-symbol
 * lookahead. Reuse the fit overlay instead of holding raw ADC rows. */
#define RT_ML_FIT_LAG 22u
typedef struct {int32_t sum;int16_t ring[17];int16_t last;uint8_t rad,have,pos;} RtMlFitBox;
typedef struct {RtMlFitBox box[3];int32_t sum_y[RT_ML_FIT_LAG+1],sum_z[RT_ML_FIT_LAG+1];unsigned emitted,group,next;} RtMlFitSmooth;
_Static_assert(sizeof(RtMlFitSmooth)<=RT_ML_MAX*sizeof(int16_t),"streaming fit overlay");

typedef struct {
 bool stop; /* set by a cooperating metric provider, outside scratch */
 union {
 uint8_t rs_path[RT_ML_MAX];
 struct {
  uint64_t path[RT_ML_MAX];
  uint16_t a[64],b[64],m[128];
 } hard;
 struct {
  union {
   struct {uint16_t cp[RT_ML_DEPTH][64],leaf[RT_ML_LEAF+1][64];
    uint16_t a[64],b[64],back[64],m[128];};
   struct {int16_t zs[RT_ML_MAX];union {int16_t ys[RT_ML_MAX];RtMlFitSmooth stream;};} fit;
   RtRsScratch rs;
  };
  union {
   struct {int8_t mean[RT_ML_MAX][RT_ML_SPS];uint8_t variance[RT_ML_MAX];};
   struct {int16_t precise_mean[300][RT_ML_SPS];uint16_t precise_variance[300];};
  };
 } soft;
 struct {
  RtMlHdRow cp[RT_ML_DEPTH],a,b;
  uint8_t leaf[RT_ML_LEAF][RT_ML_TRACE_BYTES];
  uint16_t m[128];
 } hd;
 };
} RtMlWork;
/* Input is immutable during a protected call. coarse_phase uses a
 * coarse-to-fine phase grid; pre_fast enables the experimental preamble
 * gating and full streaming lookahead. Both default false for the oracle. */
typedef struct {uint16_t (*sample)(void*,unsigned);void*ctx;unsigned count;bool (*cancel)(void*);void (*service)(void*);bool coarse_phase,pre_fast;} RtMlInput;
/* Costs for fixed-point model provider: y is ADC minus current DC, Q4,
 * the previous symbol is used for the whitened residual, gain Q10,
 * alpha Q8 (0..256). The generator uses the same frozen coefficients. */
typedef struct {const int16_t (*y)[RT_ML_SPS];int16_t gain_q10;uint16_t alpha_q8;} RtMlModel;
/* Complementary branches have identical waveform energy. Cache half
 * the penalty row once for each fixed gain/whitening model. */
void rt_ml_metric_penalty(int16_t,unsigned,int32_t[64]);
void rt_ml_metric_cached(const int16_t[RT_ML_SPS],const int16_t*,int16_t,unsigned,const int32_t[64],uint16_t[128]);
void rt_ml_metric_row(const int16_t[RT_ML_SPS],const int16_t*,int16_t,unsigned,uint16_t[128]);
void rt_ml_metric(void*,unsigned,uint16_t[128]);
bool rt_ml_hard(RtMlWork*,unsigned,RtMlMetric,void*,const int8_t[40],int8_t*);
bool rt_ml_hdlc(RtMlWork*,unsigned,RtMlMetric,void*,const int8_t[40],unsigned,int8_t*);
bool rt_ml_soft(RtMlWork*,unsigned,RtMlMetric,void*,const int8_t[40],RtMlExpectation,void*);
#endif

