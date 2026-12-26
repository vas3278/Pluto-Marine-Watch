#ifndef PMW_ROBUST_H
#define PMW_ROBUST_H
#include "rt/platforms/radtel-tr880g/tmr_ais_live.h"
#include <math.h>
#include "resample_coeff.h"
#define RT_WIN 19200
#define RT_STEP 15360
#define RT_HIST 64
#define RECENT 64
struct seen_frame {uint64_t time;unsigned len;unsigned char bytes[128];};
struct robust {
    float history[RT_HIST],win[RT_WIN],sort[RT_WIN];
    uint16_t pcm[RT_WIN];
    RtTmrAis rt;
    uint64_t input,output,base;
    unsigned used,seen_iq,head,seen_count,phase;
    uint64_t need;
    float prev_i,prev_q;
    unsigned ch;
    ais_fn cb;
    int error;
    struct seen_frame dedup[RECENT];
};
static int admit_frame(struct robust *r,unsigned ch,ais_fn cb,const unsigned char *p,unsigned n,uint64_t t){
    for(unsigned j=0;j<r->seen_count;++j){
        struct seen_frame *s=&r->dedup[j];
        uint64_t diff=t>s->time?t-s->time:s->time-t;
        if(diff<=120&&s->len==n&&!memcmp(s->bytes,p,n))return 0;
    }
    struct seen_frame *s=&r->dedup[r->head];
    s->time=t;s->len=n;memcpy(s->bytes,p,n);
    r->head=(r->head+1)%RECENT;if(r->seen_count<RECENT)++r->seen_count;
    return cb(ch,p,n*8);
}
static _Thread_local struct robust *current_rt;
void rt_ais_replay_accepted(const uint8_t *raw,unsigned n){(void)raw;(void)n;}
void pmw_rt_accepted_at(const uint8_t *raw,unsigned n,uint32_t start){
    struct robust *r=current_rt;
    if(!r||r->error||n<7||n>128||crc(raw,n)!=0xf0b8)return;
    /* Radio wraps a slightly clipped preamble start; clamp at epoch start. */
    int32_t signed_start=(int32_t)start;
    uint64_t t=(signed_start<0&&(uint64_t)(-(int64_t)signed_start)>r->base)?0:
        (uint64_t)((int64_t)r->base+signed_start);
    if(admit_frame(r,r->ch,r->cb,raw,n-2,t))r->error=1;
}
static int compare_float(const void *a,const void *b){
    float x=*(const float*)a,y=*(const float*)b;
    return (x>y)-(x<y);
}
static float exact_kth(float *a,unsigned n,unsigned k){
    unsigned lo=0,hi=n-1;
    for(unsigned iter=0;lo<hi&&iter<32;++iter){
        float pivot=a[lo+(hi-lo)/2];unsigned i=lo,j=lo,l=hi;
        while(j<=l){
            if(a[j]<pivot){float v=a[i];a[i++]=a[j];a[j++]=v;}
            else if(a[j]>pivot){float v=a[l];a[l--]=a[j];a[j]=v;}
            else ++j;
        }
        if(k<i)hi=i-1;else if(k>l)lo=l+1;else return pivot;
    }
    if(lo<hi)qsort(a+lo,hi-lo+1,sizeof(float),compare_float);
    return a[k];
}
static float fast_phase(float y,float x){
    float ay=y<0?-y:y,ax=x<0?-x:x;
    if(ax+ay==0)return 0;
    float z=(ax<ay?ax:ay)/(ax<ay?ay:ax);
    float a=z*(0.7853981634f+0.273f*(1.f-z));
    if(ay>ax)a=1.5707963268f-a;
    if(x<0)a=3.1415926536f-a;
    return y<0?-a:a;
}
static int decode_window(struct robust *r,unsigned n,unsigned ch,ais_fn cb){
    if(n<100)return 0;
    memcpy(r->sort,r->win,n*sizeof(float));
    float lower=exact_kth(r->sort,n,(n-1)/2);
    float upper=exact_kth(r->sort,n,n/2);
    float med=(lower+upper)*.5f;
    double sum=0,square=0;
    for(unsigned j=0;j<n;++j){double v=r->win[j];sum+=v;square+=v*v;}
    double var=square/n-(sum/n)*(sum/n);
    float sd=(float)sqrt(var>0?var:0);
    float gain=105.f/(sd>1e-8f?sd:1e-8f);
    for(unsigned j=0;j<n;++j){
        float v=2002.f+(r->win[j]-med)*gain;
        r->pcm[j]=(uint16_t)(v<0?0:v>4095?4095:lrintf(v));
    }
    memset(&r->rt,0,sizeof r->rt);rt_tmr_ais_enter(&r->rt);
    r->rt.capture=true;r->rt.schedule.phase=RT_AIS_LISTEN;r->rt.settings.sql=0;
    r->ch=ch;r->cb=cb;current_rt=r;
    for(unsigned pos=0;pos<n&&!r->error;){
        unsigned take=n-pos;if(take>RT_AIS_DMA_BLOCK)take=RT_AIS_DMA_BLOCK;
        rt_tmr_ais_block(&r->rt,r->pcm+pos,take,pos/38u);pos+=take;
        rt_tmr_ais_work_shared(&r->rt,pos/38u);
    }
    if(!r->error)rt_tmr_ais_finish(&r->rt,n/38u);
    current_rt=NULL;
    if(r->rt.gaps||r->rt.overflow||r->rt.lost_samples||r->rt.fast_queue_drop||r->rt.fault)r->error=1;
    return r->error;
}
static int robust_sample(struct robust *r,float i,float q,unsigned ch,ais_fn cb){
    float d=r->seen_iq?fast_phase(r->prev_i*q-r->prev_q*i,r->prev_i*i+r->prev_q*q):0.f;
    if(!r->seen_iq)r->need=phase_hi[0];
    r->prev_i=i;r->prev_q=q;r->seen_iq=1;
    uint64_t input=r->input++;
    r->history[input%RT_HIST]=d;
    /* Centered 96/125 polyphase, bounded by 27 input taps and 13 sample lookahead. */
    if(input==r->need){
        unsigned p=r->phase,n=phase_count[p];
        const float *c=phase_coeff[p];
        unsigned k=(unsigned)(input-(n-1))&(RT_HIST-1);
        float y=0;
        for(unsigned j=0;j<n;++j)y+=r->history[(k+j)&(RT_HIST-1)]*c[j];
        unsigned next=p+29,advance=1;
        if(next>=96){next-=96;++advance;}
        r->need+=advance+phase_hi[next]-phase_hi[p];
        r->phase=next;
        ++r->output;r->win[r->used++]=y;
        if(r->used==RT_WIN){
            if(decode_window(r,RT_WIN,ch,cb))return 1;
            memmove(r->win,r->win+RT_STEP,(RT_WIN-RT_STEP)*sizeof(float));
            r->used=RT_WIN-RT_STEP;r->base+=RT_STEP;
        }
    }
    return 0;
}
#endif
