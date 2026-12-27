/*
 * Reconstructed receive-only AIS prototype (not recovered prior commit).
 * Processes validated PMD1 payloads AFTER primary PMW2 ingest succeeded.
 * Existing PCM, capture, IQ count, RF and hardware paths are unchanged.
 * ITU-R M.1371-6 Annex 2; 50k complex samples/s, 9600 bits/s, NRZI,
 * training + HDLC delimiter, unstuff + CRC-X25 residue 0xf0b8.
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#define LANES 5
#define MAX_RAW 1300
#define MAX_RECORD 208
#define MAX_ROUTES 96
typedef int (*ais_fn)(unsigned, const void *, unsigned);
static uint16_t crc(const unsigned char *p,unsigned n) {
    uint16_t c=0xffff;
    for(unsigned i=0;i<n;++i){
        c^=p[i];
        for(unsigned j=0;j<8;++j)c=(c>>1)^((c&1)?0x8408:0);
    }
    return c;
}
#include "robust.h"
struct lane { unsigned prev,seen,shift,n,opened,history; unsigned char raw[MAX_RAW]; };
struct rx {
    struct lane lane[LANES];
    float i,q,dc,d1,d2;
    unsigned seen,clock,next_lane,last_n;
    uint64_t ticks,last,next;
    unsigned char previous[128];
    struct robust robust;
};
struct parser {
    unsigned route_count,count,route[2],used;
    unsigned char digital[MAX_ROUTES],rest[MAX_RECORD];
    unsigned char disabled[2],fresh[2];
    struct rx channels[2];
    ais_fn callback;
    int failed,finished;
};
static int frame(struct rx *s,struct lane *l,unsigned ch,ais_fn cb) {
    unsigned char bytes[128]={0};
    unsigned ones=0,n=0;
    for(unsigned j=0;j+8<l->n;++j){
        unsigned b=l->raw[j];
        if(ones==5){if(b)return 0;ones=0;continue;}
        ones=b?ones+1:0;
        if(n>=sizeof(bytes)*8)return 0;
        bytes[n/8]|=b<<(n%8);++n;
    }
    if(n<56||n%8||crc(bytes,n/8)!=0xf0b8)return 0;
    unsigned len=n/8-2;
    /* Same physical packet recognized by neighboring hypotheses. */
    if(s->last_n==len&&s->ticks-s->last<30&&!memcmp(s->previous,bytes,len))return 0;
    s->last_n=len;s->last=s->ticks;memcpy(s->previous,bytes,len);
    uint64_t n50=((uint64_t)(24+8+l->n)*125)/24;
    uint64_t start=s->ticks>n50?s->ticks-n50:0;
    return admit_frame(&s->robust,ch,cb,bytes,len,start*96/125);
}
static int bit(struct rx *s,struct lane *l,unsigned b,unsigned ch,ais_fn cb) {
    l->shift=(l->shift<<1)|b;
    if(l->history<24)++l->history;
    if(l->opened){
        if(l->n>=MAX_RAW){l->opened=0;l->n=0;}
        else l->raw[l->n++]=b;
    }
    if((l->shift&255)==0x7e){
        int rc=(l->opened&&l->n>8)?frame(s,l,ch,cb):0;
        unsigned train=(l->shift>>8)&65535u;
        unsigned mismatch=__builtin_popcount(train^0xaaaau);
        l->opened=l->history>=24&&(mismatch<=2||mismatch>=14);l->n=0;
        return rc;
    }
    return 0;
}
static int32_t s24(const unsigned char *p) {
    uint32_t v=p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16);
    return (int32_t)(v^0x800000)-0x800000;
}
static int samples(struct rx *s,const unsigned char *p,unsigned ch,ais_fn cb) {
    for(unsigned k=0;k<32;++k,p+=6){
        float i=s24(p),q=s24(p+3);
        if(robust_sample(&s->robust,i,q,ch,cb))return 1;
        if(!s->seen){s->i=i;s->q=q;s->seen=1;s->next_lane=LANES-1;continue;}
        float x=s->i*q-s->q*i,y=s->i*i+s->q*q;
        float ax=x<0?-x:x,ay=y<0?-y:y;
        float d=ax+ay>0?x/(ax+ay):0;
        s->i=i;s->q=q;++s->ticks;
        s->dc+=(d-s->dc)*(1.f/128.f);
        unsigned sign=(d+s->d1+s->d2)/3.f>=s->dc;
        s->d2=s->d1;s->d1=d;
        /* Sum of five uniformly offset 24/125 clocks is 120/125.
         * At most one symbol hypothesis decision per sample. */
        s->clock+=120;
        if(s->clock>=125){
            s->clock-=125;
            struct lane *l=&s->lane[s->next_lane];
            s->next_lane=s->next_lane?s->next_lane-1:LANES-1;
            unsigned b=sign==l->prev;l->prev=sign;
            if(!l->seen){l->seen=1;continue;}
            if(bit(s,l,b,ch,cb))return 1;
        }
    }
    return 0;
}
unsigned pmw_ais_abi(void){return 1;}
void *pmw_ais_new(const unsigned char *digital,unsigned n,unsigned ch1,unsigned ch2) {
    unsigned count=(ch2==UINT32_MAX)?1:2;
    if(!digital||!n||n>MAX_ROUTES||ch1>=n||!digital[ch1]||
       (count==2&&(ch2>=n||ch2==ch1||!digital[ch2])))return NULL;
    struct parser *s=calloc(1,sizeof *s);
    if(!s)return NULL;
    s->route_count=n;s->count=count;s->route[0]=ch1;s->route[1]=ch2;
    memcpy(s->digital,digital,n);
    return s;
}
void pmw_ais_free(void *p){free(p);}
/* Ingest-owner only, after validating and feeding a complete PMD1 page.
 * Keep the transport parser and IQ ordinal even when DSP is disabled. */
int pmw_ais_set_enabled(void *h,unsigned ch,unsigned enabled){
    struct parser *s=h;
    if(!s||s->failed||s->finished||enabled>1)return 1;
    for(unsigned k=0;k<s->count;++k)if(s->route[k]==ch){
        if(s->disabled[k]==!enabled)return 0;
        uint64_t next=s->channels[k].next;
        memset(&s->channels[k],0,sizeof s->channels[k]);
        s->channels[k].next=next;s->disabled[k]=!enabled;
        /* A partial record may straddle the command page boundary. */
        s->fresh[k]=enabled;
        return 0;
    }
    return 1;
}
static uint64_t le(const unsigned char *p,unsigned n) {
    uint64_t v=0;
    for(unsigned i=0;i<n;++i)v|=(uint64_t)p[i]<<(8*i);
    return v;
}
static unsigned length(const struct parser *s,const unsigned char *p) {
    if(le(p,4)!=0x32574d50u||p[5]>=s->route_count)return 0;
    if(p[4]==1&&p[6]==32&&!p[7]&&!s->digital[p[5]])return 80;
    if(p[4]==2&&p[6]==32&&!p[7]&&s->digital[p[5]])return 208;
    if(p[4]==3&&p[6]==1&&p[7]<32)return 32;
    return 0;
}
static const char *accept(struct parser *s,const unsigned char *p,ais_fn cb) {
    if(p[4]!=2)return NULL;
    for(unsigned k=0;k<s->count;++k)if(s->route[k]==p[5]){
        struct rx *r=&s->channels[k];
        if(le(p+8,8)!=r->next||r->next>UINT64_MAX-32)return "AIS IQ discontinuity";
        r->next+=32;
        if(s->disabled[k])return NULL;
        if(s->fresh[k]){s->fresh[k]=0;return NULL;}
        return samples(r,p+16,p[5],cb)?"AIS callback failed":NULL;
    }
    return NULL;
}
const char *pmw_ais_feed(void *h,const unsigned char *p,size_t n,ais_fn cb) {
    struct parser *s=h;
    if(!s||(!p&&n)||!cb||s->failed||s->finished)return "AIS input unavailable";
    s->callback=cb;
    while(n||s->used>=16){
        const unsigned char *record=p;unsigned need;
        if(s->used||n<16){
            if(s->used<16){
                unsigned k=16-s->used;if(k>n)k=(unsigned)n;
                memcpy(s->rest+s->used,p,k);s->used+=k;p+=k;n-=k;
                if(s->used<16)return NULL;
            }
            record=s->rest;
        }
        need=length(s,record);
        if(!need){s->failed=1;return "AIS compact header invalid";}
        if(record==s->rest){
            unsigned k=need-s->used;if(k>n)k=(unsigned)n;
            memcpy(s->rest+s->used,p,k);s->used+=k;p+=k;n-=k;
            if(s->used<need)return NULL;
            s->used=0;
        }else if(n<need){
            memcpy(s->rest,p,n);s->used=(unsigned)n;return NULL;
        }else{p+=need;n-=need;}
        const char *err=accept(s,record,cb);
        if(err){s->failed=1;return err;}
    }
    return NULL;
}
const char *pmw_ais_finish(void *h) {
    struct parser *s=h;
    if(!s||s->used||s->failed)return "AIS trailing partial record or failed stream";
    if(s->finished)return NULL;
    s->finished=1;
    if(s->callback)for(unsigned j=0;j<s->count;++j){
        if(s->disabled[j])continue;
        struct robust *r=&s->channels[j].robust;
        if(r->used&&decode_window(r,r->used,s->route[j],s->callback)){s->failed=1;return "AIS final decode failed";}
    }
    return NULL;
}
