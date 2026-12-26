#ifndef RT_AIS_SCHEDULER_H
#define RT_AIS_SCHEDULER_H
#include <stdbool.h>
#include <stdint.h>
typedef enum {RT_AIS_CH1,RT_AIS_CH2,RT_AIS_ALTERNATE} RtAisMode;
typedef enum {RT_AIS_STOP,RT_AIS_TUNE,RT_AIS_SETTLE,RT_AIS_LISTEN,RT_AIS_FAULT} RtAisPhase;
typedef struct {uint32_t dwell_ms,settle_ms,timeout_ms,max_frame_ms;RtAisMode mode;} RtAisScheduleConfig;
typedef struct {RtAisPhase phase;uint8_t channel;uint32_t epoch,since,frame_since;bool busy_seen;RtAisMode mode;} RtAisSchedule;
typedef struct {bool enabled,tune_ok,tune_error,frame_busy;uint32_t tune_epoch;} RtAisScheduleInput;
typedef struct {RtAisPhase phase;uint32_t hz,epoch;bool tune,listen,reset_decoder;} RtAisScheduleOutput;
RtAisScheduleOutput rt_ais_schedule(RtAisSchedule *,RtAisScheduleConfig,RtAisScheduleInput,uint32_t);
#endif
