#ifndef RT_AIS_DMA_STREAM_H
#define RT_AIS_DMA_STREAM_H
#include "ais_preamble_block.h"
#include "ais_payload_stream.h"
#define RT_AS_LANES 3u
/* One continuous RF epoch. DMA data are owned by the caller. A terminal
 * non-VALID event schedules a deferred decoder, never invokes it here.
 * On GAP/CANCELED the owner must check epoch continuity before retrying. */
typedef void (*RtAsEvent)(void*,const RtPayloadStream*);
typedef struct {
 RtPreBlock pre;
 RtPayloadStream lane[RT_AS_LANES];
 uint32_t epoch_base,last_head;
 uint32_t candidates,valid,failed,busy,gaps,peak_active,observations,trellis_steps;
 bool active;
} RtAisDmaStream;
void rt_as_init(RtAisDmaStream*);
/* Return false only on bad input/cancellation. Event pointers are borrowed
 * until callback returns. The callback must pin fallback ranges immediately;
 * never perform slow decoding from within this callback. */
bool rt_as_push(RtAisDmaStream*,const RtMlInput*,uint32_t base,bool final,RtAsEvent,void*);
uint32_t rt_as_retain_from(const RtAisDmaStream*);
/* First sample to keep for a candidate's full-record fallback, clipped
 * to its RF epoch. A completed callback may use the same helper. */
uint32_t rt_as_frame_from(const RtPayloadStream*,uint32_t epoch_base);
#endif
