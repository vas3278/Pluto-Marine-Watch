#ifndef RT_AIS_RATE_H
#define RT_AIS_RATE_H
/* Default archival/diagnostic ADC: 5 SPS; production uses 4 SPS.
 * Timer, DMA and DSP must be built with the same selection. */
#ifndef RT_ML_SPS
#define RT_ML_SPS 5
#endif
#if RT_ML_SPS != 4 && RT_ML_SPS != 5
#error Unsupported AIS rate
#endif
#if RT_ML_SPS == 4
#define RT_ML_RATE 38402u
#define RT_ML_TIMER_DIV 1953u
#else
#define RT_ML_RATE 47985u
#define RT_ML_TIMER_DIV 1563u
#endif
#define RT_ML_PRE_N (32u*RT_ML_SPS+1u)
#define RT_ML_MS_SAMPLES(ms) (((ms)*RT_ML_RATE+500u)/1000u)
#endif
