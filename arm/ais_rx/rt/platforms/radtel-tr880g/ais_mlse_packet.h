#ifndef RT_AIS_MLSE_PACKET_H
#define RT_AIS_MLSE_PACKET_H
#include "ais_mlse.h"
#include "ais_preamble.h"
/* The ADC storage belongs to the acquisition ring, not decoder scratch. */
typedef struct {RtMlWork trellis;int32_t penalty[64];int16_t dc[RT_ML_MAX];int8_t level[RT_ML_MAX];} RtMlPacketWork;
typedef struct {uint8_t raw[80];uint8_t bytes,iterations;int16_t gain_q10;int32_t start_q16,period_q16;bool fcs_bad;} RtMlPacket;
/* Return CRC-valid, byte-aligned HDLC packet, not only supported AIS types.
 * Candidate start is the first training symbol (may be slightly clipped).
 * No allocation, no packet-dependent CRC trials. */
/* Full precision regression oracle and bounded adaptive widening path. */
bool rt_ml_packet_reference(RtMlPacketWork*,const RtMlInput*,int32_t,int,RtMlPacket*);
bool rt_ml_packet(RtMlPacketWork*,const RtMlInput*,int32_t start_q16,int polarity,RtMlPacket*);
bool rt_ml_packet_budget(RtMlPacketWork*,const RtMlInput*,int32_t,int,bool economical,RtMlPacket*);
/* Short-prefix attempt: bounded refinements, no widening, defer if known
 * payload cannot fit. Full decoder remains the lossless fallback. */
bool rt_ml_packet_quick(RtMlPacketWork*,const RtMlInput*,int32_t,int,unsigned,RtMlPacket*);
#endif
