#ifndef RT_AIS_FAST_H
#define RT_AIS_FAST_H
#include <stdint.h>
#include <stdbool.h>
/* PA5 48 ksample/s, 9600 NRZI symbols/s. No heap/float or ML workspace. */
#define RT_FAST_BYTES 80u
#define RT_FAST_WIRE ((RT_FAST_BYTES*8u*6u/5u+8u+7u)/8u)
#define RT_FAST_GATE_N 64u
typedef struct {
 int32_t phase,peak;
 uint32_t bits,start;
 uint16_t n;
 uint8_t history_n;
 bool level,prev,have_prev,collect;
 uint8_t wire[RT_FAST_WIRE];
} RtFastLane;
typedef struct {
 int32_t dc;
 int16_t delay[16];
 uint32_t sumplus,summinus;
 uint8_t fill,index;
 bool gate,initialized;
 RtFastLane lane[2];
} RtFastRx;
typedef struct {uint32_t start,end;uint8_t raw[RT_FAST_BYTES],bytes,lane;} RtFastFrame;
enum {RT_FAST_GATE=1u,RT_FAST_SYNC=2u,RT_FAST_VALID=4u,RT_FAST_BAD=8u};
void rt_fast_reset(RtFastRx*);
unsigned rt_fast_sample(RtFastRx*,uint16_t,uint32_t,RtFastFrame*);
#endif
