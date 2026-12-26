#ifndef RT_AIS_DECODE_H
#define RT_AIS_DECODE_H
#include "navigation.h"
#include <stddef.h>
typedef struct {uint32_t mmsi;RtFix fix;char name[21];uint8_t type;bool position,named,sog_valid,cog_valid;} RtAisMessage;
typedef struct {char data[169];uint32_t ms;uint8_t total,next,len;char seq,talker[2];} RtAisPart;
typedef struct {char line[83];uint8_t len;RtAisPart part[2];uint32_t ok,bad;} RtAisNmea;
int rt_ais_decode(const uint8_t *,size_t,uint32_t,RtAisMessage *);
int rt_ais_nmea_byte(RtAisNmea *,uint8_t,uint32_t,RtAisMessage *);
bool rt_ais_fcs_ok(const uint8_t *,size_t);
int rt_ais_frame(const uint8_t *,size_t,uint32_t,RtAisMessage *);
#endif

