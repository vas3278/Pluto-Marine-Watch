/* Receive-only, continuous FM noise squelch. Fixed 16 kHz PCM, no RF calibration.
 * ABI v3. Scale-independent spectral gate, separate post-detector features.
 * No memory allocation, transcendental functions or external dependencies. */
typedef unsigned char u8;
typedef unsigned int u32;
typedef signed int i32;
typedef long long i64;
typedef struct {i32 x1,x2,y1,y2;} biquad;
typedef struct {
    float noise_power, voice_power, envelope_delta, noise_fraction;
    u32 active, carrier_valid, windows, modulation_valid;
} pmw_sql_result;
typedef struct {
    biquad high[2],voice;
    i64 high_sum,voice_sum,total_sum;
    i32 total_dc;
    u32 abs_sum;float envelope,delta;
    i32 minimum,maximum;
    u32 count,attack,hang,noise_run,tail_trim,active,window_rf,windows,modulation_valid;
    pmw_sql_result result;
} state;
typedef struct {u32 offset, active, tail_trim, close_reason;} edge;

/* Q14 Butterworth noise band, identical 2-SOS response to offline
 * prototype (coefficients rounded); Q13 sample units. Direct Form I
 * exploits ±2/1 numerator coefficients. Only per-window floats remain.
 * State output bounded ±32767; all intermediate products fit int32,
 * accumulation uses int64 for explicit overflow safety. */
/* Noise fraction of AC PCM energy, not an absolute level or stored floor.
 * Fixed engineering classifier boundaries (not user controls). The discriminator
 * noise is broad; meaningful low-band modulation reduces the high-band share.
 * Hysteresis is on the dimensionless ratio, invariant to PCM scaling. */
#define OPEN_FRACTION 0.072f
#define CLOSE_FRACTION 0.105f
#define HANG_WINDOWS 60u /* 600 ms, continuous or accumulated noise evidence */
#define TAIL_MIN_WINDOWS 30u
#define TAIL_GUARD_SAMPLES 1920u /* preserve 120 ms of noisy transition */
static inline float absf(float x){return x<0?-x:x;}
static inline i32 filt(biquad *s,i32 x,i32 b0,i32 b1,i32 a1,i32 a2){
    i32 numer=x+b1*s->x1+(b1==0?-s->x2:s->x2);
    i64 acc=(i64)(b0*numer)-(i64)(a1*s->y1)-(i64)(a2*s->y2);
    i32 y=(i32)((acc+(1<<13))>>14);
    if(y>32767)y=32767;else if(y<-32767)y=-32767;
    s->x2=s->x1;s->x1=x;s->y2=s->y1;s->y1=y;return y;
}
/* Second noise SOS has numerator exactly 1/2/1; avoid a 32-bit
 * coefficient product of the full signed sum (use 64-bit shift via mul). */
static inline i32 high2(biquad *s,i32 x){
    i64 acc=(i64)(x+2*s->x1+s->x2)*16384-(i64)(9620*s->y1)-(i64)(12514*s->y2);
    i32 y=(i32)((acc+(1<<13))>>14);
    if(y>32767)y=32767;else if(y<-32767)y=-32767;
    s->x2=s->x1;s->x1=x;s->y2=s->y1;s->y1=y;return y;
}
static void reset_voice(state *s){
    s->voice.x1=s->voice.x2=s->voice.y1=s->voice.y2=0;
    s->voice_sum=s->abs_sum=0;s->envelope=s->delta=0;
    s->modulation_valid=0;
}
static void finish_window(state *s,u32 rf){
    const float scale=256.f/(160.f*8192.f*8192.f);
    float noise=(float)(u32)(s->high_sum>>8)*scale;
    /* Center before floating conversion; avoid subtracting two nearly
     * equal float powers on a large FM discriminator DC offset. */
    i64 ac_num=160*s->total_sum-(i64)s->total_dc*s->total_dc;
    float ac=(float)(u32)(ac_num>>9)*(512.f/(160.f*160.f*8192.f*8192.f));
    /* Flat/quantization-only input is not evidence of reception. */
    u32 valid=rf && s->window_rf && s->maximum>s->minimum && ac>0.00000006f;
    float fraction=valid?noise/ac:1.f;
    s->tail_trim=0;
    if(!valid){s->active=0;s->attack=s->hang=s->noise_run=0;}
    else if(!s->active){
        s->hang=s->noise_run=0;
        if(fraction<=OPEN_FRACTION){
            if(++s->attack>=3){s->active=1;s->attack=0;}
        }else s->attack=0;
    }else{
        s->attack=0;
        /* Leaky evidence prevents isolated noise dips from pinning open. */
        if(fraction>=CLOSE_FRACTION){
            ++s->noise_run;
            if(++s->hang>=HANG_WINDOWS){
                // Only a contiguous suffix, never a recovered speech pause.
                // Marker is for listening copies; saved PCM remains intact.
                if(s->noise_run>=TAIL_MIN_WINDOWS)
                    s->tail_trim=s->noise_run*160u-TAIL_GUARD_SAMPLES;
                s->active=0;s->hang=s->noise_run=0;
            }
        }else{
            s->noise_run=0;
            if(fraction<=OPEN_FRACTION)s->hang=s->hang>2?s->hang-2:0;
        }
    }
    s->result.noise_fraction=fraction;
    s->result.noise_power=noise;
    s->result.voice_power=(float)(u32)(s->voice_sum>>8)*(256.f/(160.f*8192.f*8192.f));
    /* Difference between successive 10ms mean absolute voice envelopes. */
    float env=(float)s->abs_sum*(1.f/(160.f*8192.f));
    s->delta=0.9f*s->delta+0.1f*absf(env-s->envelope);
    s->envelope=env;
    s->result.envelope_delta=s->delta;
    s->result.active=s->active;
    s->result.carrier_valid=valid;
    s->result.modulation_valid=s->modulation_valid && valid;
    s->result.windows=++s->windows;
    if(!s->active && !s->attack)reset_voice(s);
    s->count=0;s->high_sum=s->voice_sum=s->abs_sum=s->total_sum=0;s->total_dc=0;
    s->minimum=32767;s->maximum=-32768;
}
u32 pmw_sql_abi(void){return 3;}
u32 pmw_sql_state_size(void){return (u32)sizeof(state);}
/* Edges are offsets in this block; a decision applies only after the
 * completed observation window, so prior PCM is not retrospectively edited.
 * Caller reserves n/160+3 edges. RF validity refers to validated metric data.
 * Independent gate and envelope outputs; the latter never gates PCM v2. */
i32 pmw_sql_feed(void *opaque,const u8 *pcm,u32 n,u32 rf,
                 edge *edges,u32 capacity,pmw_sql_result *out){
    if(!opaque || !pcm || !edges || !out || n>16000 || capacity<n/160+3)return -1;
    state *s=opaque;u32 e=0;
    if(!rf){s->window_rf=0;s->attack=s->hang=s->noise_run=s->tail_trim=0;
        if(s->active){s->active=0;edges[e++]=(edge){0,0,0,2};}
        s->result.carrier_valid=s->result.modulation_valid=0;
    }
    for(u32 i=0;i<n;i++){
        i32 raw=(i32)((u32)pcm[2*i]|((u32)pcm[2*i+1]<<8));
        if(raw>=32768)raw-=65536;
        if(!s->count){s->minimum=raw;s->maximum=raw;s->window_rf=rf;}
        if(raw<s->minimum)s->minimum=raw;
        if(raw>s->maximum)s->maximum=raw;
        i32 x=raw>>2;
        s->total_sum+=(i64)(x*x);s->total_dc+=x;
        i32 h=high2(&s->high[1],filt(&s->high[0],x,491,-2,1637,12314));
        s->high_sum+=(i64)(h*h);
        /* Extension stage starts only on carrier candidate/open; no FFT or
         * per-sample Python. It is intentionally not a speech classifier. */
        if(s->active || s->attack){
            i32 v=filt(&s->voice,x,6054,0,-19093,4275);
            s->voice_sum+=(i64)(v*v);s->abs_sum+=(u32)(v<0?-v:v);s->modulation_valid=1;
        }
        if(++s->count==160){
            u32 before=s->active;finish_window(s,rf);
            if(before!=s->active)edges[e++]=(edge){i+1,s->active,s->tail_trim,s->active?0u:(s->result.carrier_valid?1u:2u)};
        }
    }
    s->result.active=s->active;
    *out=s->result;return (i32)e;
}
