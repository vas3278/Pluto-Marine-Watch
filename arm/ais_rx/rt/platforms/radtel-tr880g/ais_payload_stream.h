#ifndef RT_AIS_PAYLOAD_STREAM_H
#define RT_AIS_PAYLOAD_STREAM_H
#include "ais_preamble.h"
#if RT_ML_SPS != 4
#error "DMA payload stream requires exactly four samples/symbol"
#endif
#define RT_AIS_DMA_BLOCK 128u
#define RT_PS_MAX_BYTES 80u
#define RT_PS_ADVANCE 32u
#define RT_PS_LOOK 16u
#define RT_PS_WINDOW (RT_PS_ADVANCE+RT_PS_LOOK)
#define RT_PS_MAX_SYMBOLS RT_ML_MAX
typedef enum {
 RT_PS_IDLE,RT_PS_ACTIVE,RT_PS_VALID,RT_PS_BAD_FORMAT,RT_PS_BAD_FCS,
 RT_PS_TIMEOUT,RT_PS_GAP,RT_PS_TRUNCATED,RT_PS_CANCELED,RT_PS_BUSY
} RtPsStatus;
/* All sample coordinates are absolute unsigned counters within one RF epoch.
 * start_frac and sample_frac are fractional parts in Q16. */
typedef struct {uint16_t bits,length;uint8_t ones,head,flagpos;bool free;} RtPsWire;
typedef struct {
 uint32_t start_sample,sample_pos,period_q16,epoch_base;
 uint16_t start_frac,sample_frac,t,decoded,correlation;
 int16_t dc_q4,initial_dc_q4;
 uint32_t gain_q10,initial_gain_q10;
 int8_t polarity;
 uint8_t status,bytes,pending,shift,ones,prev;
 uint16_t bits,crc;
 RtPsWire wire;
 uint8_t hist; /* six known/committed NRZI levels at window boundary */
 uint8_t raw[RT_PS_MAX_BYTES];
 bool adaptive;
 uint16_t updates,phase_updates,windows;
 uint16_t observations,trellis_steps;
} RtPayloadStream;
bool rt_ps_start(RtPayloadStream*,uint32_t base,const RtMlCandidate*,bool adaptive);
RtPsStatus rt_ps_push(RtPayloadStream*,const RtMlInput*,uint32_t base,bool final);
uint32_t rt_ps_retain_from(const RtPayloadStream*);
#endif
