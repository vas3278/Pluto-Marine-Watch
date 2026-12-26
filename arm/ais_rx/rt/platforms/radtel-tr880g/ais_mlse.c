#include "ais_mlse.h"
#include "ais_mlse_model.h"
#include <string.h>
#define INF 65535u
#define CAP 65534u
#define BIG 0x3fffffffu
_Static_assert(sizeof(RtMlWork)<=8192u,"MLSE workspace exceeds 8 KiB");
static unsigned add(uint16_t a,uint16_t b){return a==INF?BIG:(unsigned)a+b;}
static uint16_t norm(unsigned x,unsigned best){return x==BIG?INF:(uint16_t)(x-best>CAP?CAP:x-best);}
static unsigned minimum(unsigned a,unsigned b){return a<b?a:b;}
static int req(const int8_t*k,unsigned t){return t+3u<40u?k[t+3u]:0;}
static bool allowed(unsigned s,int r){return !r||((s&1u)?r>0:r<0);}
static inline uint64_t advance_impl(const uint16_t *a,uint16_t *b,const uint16_t*m,int r,bool trace){
 unsigned raw[64],best=BIG;uint64_t path=0;
 for(unsigned s=0;s<64;s++){
  unsigned x=add(a[s>>1],m[s]),y=add(a[(s>>1)+32],m[64+s]);
  raw[s]=allowed(s,r)?minimum(x,y):BIG;
  if(trace&&y<x)path|=UINT64_C(1)<<s;
  if(raw[s]<best)best=raw[s];
 }
 for(unsigned s=0;s<64;s++)b[s]=norm(raw[s],best);
 return path;
}
static uint64_t advance(const uint16_t *a,uint16_t *b,const uint16_t*m,int r){return advance_impl(a,b,m,r,true);}
static void advance_cost(const uint16_t *a,uint16_t *b,const uint16_t*m,int r){
#ifdef RT_HD_ORACLE
 (void)advance(a,b,m,r);
#else
 (void)advance_impl(a,b,m,r,false);
#endif
}
static unsigned best_state(const uint16_t*a,unsigned n){
 unsigned best=0;for(unsigned i=1;i<n;i++)if(a[i]<a[best])best=i;return best;
}
bool rt_ml_hard(RtMlWork*w,unsigned n,RtMlMetric metric,void*ctx,const int8_t k[40],int8_t*out){
 if(!n||n>RT_ML_MAX||!metric||!out)return false;
 w->stop=false;uint16_t*a=w->hard.a,*b=w->hard.b;memset(a,0,128);
 for(unsigned t=0;t<n;t++){
  metric(ctx,t,w->hard.m);if(w->stop)return false;w->hard.path[t]=advance(a,b,w->hard.m,req(k,t));
  uint16_t*tmp=a;a=b;b=tmp;
 }
 unsigned s=best_state(a,64);
 memset(out,1,n);for(unsigned t=n;t-->0;){
  unsigned i=t+3;if(i<n)out[i]=(s&1u)?1:-1;
  s=(s>>1)+32u*(unsigned)((w->hard.path[t]>>s)&1u);
 }
 /* Reference traceback initializes the first d symbols to the recovered
  * prefix state, not the default +1; i=0..2 come from the initial state. */
 for(unsigned i=3;i-->0;){if(i<n)out[i]=(s&1u)?1:-1;s>>=1;}
 return true;
}
typedef struct {RtMlWork*w;RtMlMetric m;void*ctx;const int8_t*k;RtMlExpectation sink;void*user;} Soft;
static __attribute__((noinline)) bool soft_forward(Soft*s,unsigned lo,unsigned hi,const uint16_t*start,uint16_t*out){
 uint16_t*a=s->w->soft.a,*b=s->w->soft.b;memcpy(a,start,128);
 for(unsigned t=lo;t<hi;t++){s->m(s->ctx,t,s->w->soft.m);if(s->w->stop)return false;advance_cost(a,b,s->w->soft.m,req(s->k,t));uint16_t*tmp=a;a=b;b=tmp;}
 memcpy(out,a,128);return true;
}
static __attribute__((noinline)) bool soft_step(Soft*s,unsigned t,const uint16_t*a){
 uint16_t*m=s->w->soft.m,*back=s->w->soft.back,*next=s->w->soft.a;
 unsigned value[128],best=BIG,minback=BIG;int r=req(s->k,t);
 s->m(s->ctx,t,m);if(s->w->stop)return false;
 for(unsigned j=0;j<128;j++){
  unsigned st=j&63,p=j>>1;
  unsigned v=add(a[p],m[j]);if(!allowed(st,r)||back[st]==INF||v==BIG)v=BIG;else v+=back[st];
  value[j]=v;if(v<best)best=v;
 }
 uint32_t den=0,second[RT_ML_SPS]={0};int32_t mean[RT_ML_SPS]={0};
 for(unsigned j=0;j<128;j++){
  if(value[j]==BIG)continue;
  unsigned delta=(value[j]-best+1u)/2u;if(delta>=1537)continue;
  unsigned q=ml_exp[delta];den+=q;
  for(unsigned i=0;i<RT_ML_SPS;i++){mean[i]+=(int32_t)q*ml_t[j][i];second[i]+=q*ml_t2[j][i];}
 }
 int16_t mu[RT_ML_SPS]={0};uint16_t sec[RT_ML_SPS]={0};
 if(den)for(unsigned i=0;i<RT_ML_SPS;i++){mu[i]=(int16_t)(mean[i]/(int32_t)den);sec[i]=(uint16_t)(second[i]/den);}
 s->sink(s->user,t,mu,sec);
 unsigned raw[64];
 for(unsigned p=0;p<64;p++){
  unsigned j=2*p,x=allowed(j&63,r)?add(back[j&63],m[j]):BIG,y=allowed((j+1)&63,r)?add(back[(j+1)&63],m[j+1]):BIG;
  raw[p]=minimum(x,y);if(raw[p]<minback)minback=raw[p];
 }
 for(unsigned p=0;p<64;p++)next[p]=norm(raw[p],minback);
 memcpy(back,next,128);return true;
}
static bool soft_rec(Soft*s,unsigned lo,unsigned hi,const uint16_t*start,unsigned depth){
 if(hi-lo<=RT_ML_LEAF){
  uint16_t(*leaf)[64]=s->w->soft.leaf;memcpy(leaf[0],start,128);
  for(unsigned t=lo;t<hi;t++){s->m(s->ctx,t,s->w->soft.m);if(s->w->stop)return false;advance_cost(leaf[t-lo],leaf[t-lo+1],s->w->soft.m,req(s->k,t));}
  for(unsigned t=hi;t-->lo;)if(!soft_step(s,t,leaf[t-lo]))return false;
  return true;
 }
 unsigned mid=(lo+hi)/2;uint16_t*cp=s->w->soft.cp[depth];if(!soft_forward(s,lo,mid,start,cp))return false;
 return soft_rec(s,mid,hi,cp,depth+1)&&soft_rec(s,lo,mid,start,depth+1);
}
bool rt_ml_soft(RtMlWork*w,unsigned n,RtMlMetric m,void*ctx,const int8_t k[40],RtMlExpectation sink,void*user){
 if(!n||n>RT_ML_MAX||!m||!sink)return false;
 w->stop=false;uint16_t start[64]={0};memset(w->soft.back,0,128);Soft s={w,m,ctx,k,sink,user};return soft_rec(&s,0,n,start,0);
}
typedef struct {RtMlWork*w;RtMlMetric m;void*ctx;const int8_t*k;unsigned length,n;int8_t*out;} Hd;
static void hd_init(RtMlHdRow*r){
 for(unsigned s=0;s<RT_ML_HD;s++){r->cost[s]=s<64?0:INF;r->stuff[s]=0;}
}
/* Store unnormalized 17-bit costs in the next row plus two flag bits;
 * avoid a 904-byte stack array on the MCU. One byte per state saves
 * repeated bit extraction. Flags: 0 unreachable, 1 low16, 2 high16. Same tie order as the full group/state oracle. */
static unsigned hd_raw(const RtMlHdRow*b,const uint8_t*f,unsigned j){
 unsigned v=f[j];
 return !v?BIG:(unsigned)b->cost[j]+(v==2u?65536u:0u);
}
static void hd_put(RtMlHdRow*b,uint8_t*f,unsigned j,unsigned v){
 f[j]=(uint8_t)(v>=65536u?2u:1u);b->cost[j]=(uint16_t)v;
}
/* Before the earliest possible closing flag only groups 0..5 can
 * exist; before the payload starts only group 0 can exist. The lower
 * bound on remaining unstuffed bits follows from stuff>=0. */
static __attribute__((noinline)) bool hd_step(Hd*h,unsigned t,const RtMlHdRow*a,RtMlHdRow*b,uint8_t*path){
 unsigned i=t+3,best=BIG;uint8_t raw[RT_ML_HD]={0};int r=req(h->k,t);
 h->m(h->ctx,t,h->w->hd.m);if(h->w->stop)return false;
 if(path)memset(path,0,RT_ML_TRACE_BYTES);
#ifdef RT_HD_ORACLE
 unsigned src_limit=RT_ML_HD,dst_limit=RT_ML_HD;
#else
 unsigned first_end=40u+h->length;
 unsigned src_limit=i<=40u?64u:i<=first_end?96u:RT_ML_HD;
 unsigned dst_limit=i<40u?64u:i<first_end?96u:RT_ML_HD;
#endif
 const uint16_t *metric=h->w->hd.m;
#ifndef RT_HD_ORACLE
 if(i>=40u&&i<first_end){
  /* The payload automaton has no length-dependent branch before
     first_end. The table keeps source and bit order (tie convention)
     and 255 marks the illegal sixth NRZI one. */
  for(unsigned j=0;j<src_limit;j++){
   unsigned cost=a->cost[j];if(cost==INF)continue;
   unsigned state=ml_state[j],stuff=a->stuff[j]+(j>=94u);
   for(unsigned bit=0;bit<2;bit++){
    unsigned dest=ml_hd_payload[j][bit];if(dest==255u)continue;
    unsigned v=cost+metric[2u*state+bit];
    if(v<hd_raw(b,raw,dest)){
     hd_put(b,raw,dest,v);b->stuff[dest]=(uint8_t)stuff;if(v<best)best=v;
     if(path){unsigned shift=2u*(dest&3u);path[dest>>2]=(uint8_t)((path[dest>>2]&~(3u<<shift))|((state>>5)<<shift));}
    }
   }
  }
 }else
#endif
 for(unsigned j=0;j<src_limit;j++){
  unsigned cost=a->cost[j];if(cost==INF)continue;
  unsigned state=ml_state[j],group=ml_group[j];
  for(unsigned bit=0;bit<2;bit++){
   if(!allowed(bit,r))continue;
   unsigned g=group,stuff=a->stuff[j],hd=(bit==(state&1u));
   if(i==40u){g=0;stuff=0;}
   if(i>=40u&&g!=14u){
    if(g<6u){
     int remain=(int)h->length-(int)(i-40u)+(int)stuff;
     if(g==5u){if(hd)continue;g=0;stuff++;}
     else if(!remain){if(hd)continue;g=7;}
     else {if(remain<0)continue;g=hd?g+1u:0;}
    }else{if(hd!=(g<13u))continue;g++;}
   }
   unsigned st=((state<<1)|bit)&63u,dest=ml_slot[g][st];if(dest==255u)continue;
   unsigned v=cost+metric[2u*state+bit];
   if(v<hd_raw(b,raw,dest)){
    hd_put(b,raw,dest,v);b->stuff[dest]=(uint8_t)stuff;if(v<best)best=v;
    if(path){unsigned shift=2u*(dest&3u),code=(state>>5)|(group==13u?2u:0u);path[dest>>2]=(uint8_t)((path[dest>>2]&~(3u<<shift))|(code<<shift));}
   }
  }
 }
 for(unsigned j=0;j<dst_limit;j++){unsigned v=hd_raw(b,raw,j);b->cost[j]=norm(v,best);if(v==BIG)b->stuff[j]=0;}
 /* The inactive suffix must be reset even on a reused checkpoint row. */
 if(dst_limit<RT_ML_HD){
  memset(b->cost+dst_limit,0xff,(RT_ML_HD-dst_limit)*sizeof b->cost[0]);
  memset(b->stuff+dst_limit,0,RT_ML_HD-dst_limit);
 }
 return true;
}
static __attribute__((noinline)) bool hd_forward(Hd*h,unsigned lo,unsigned hi,const RtMlHdRow*start,RtMlHdRow*out){
 RtMlHdRow*a=&h->w->hd.a,*b=&h->w->hd.b;*a=*start;
 for(unsigned t=lo;t<hi;t++){if(!hd_step(h,t,a,b,0))return false;RtMlHdRow*z=a;a=b;b=z;}
 *out=*a;return true;
}
static unsigned hd_prev(unsigned dest,unsigned i,unsigned code){
 unsigned st=(ml_state[dest]>>1)|((code&1u)<<5),g=ml_group[dest],prior;
 if(i<=40u)prior=0;
 else if(g<=5u||g==7u)prior=ml_run[st];
 else if(g<14u)prior=g-1u;
 else prior=(code&2u)?13u:14u;
 return ml_slot[prior][st];
}
static unsigned hd_rec(Hd*h,unsigned lo,unsigned hi,const RtMlHdRow*start,unsigned end,unsigned depth){
 if(hi-lo<=RT_ML_LEAF){
  RtMlHdRow*a=&h->w->hd.a,*b=&h->w->hd.b;*a=*start;
  for(unsigned t=lo;t<hi;t++){if(!hd_step(h,t,a,b,h->w->hd.leaf[t-lo]))return 255u;RtMlHdRow*z=a;a=b;b=z;}
  for(unsigned t=hi;t-->lo;){
   unsigned i=t+3;if(i<h->n)h->out[i]=(ml_state[end]&1u)?1:-1;
   unsigned code=(h->w->hd.leaf[t-lo][end>>2]>>(2u*(end&3u)))&3u;
   end=hd_prev(end,i,code);
   if(end==255u)return 255u;
  }
  return end;
 }
 unsigned mid=(lo+hi)/2;RtMlHdRow*cp=&h->w->hd.cp[depth];if(!hd_forward(h,lo,mid,start,cp))return 255u;
 unsigned at=hd_rec(h,mid,hi,cp,end,depth+1);
 if(at==255u)return at;
 return hd_rec(h,lo,mid,start,at,depth+1);
}
bool rt_ml_hdlc(RtMlWork*w,unsigned n,RtMlMetric m,void*ctx,const int8_t k[40],unsigned length,int8_t*out){
 if(!n||n>RT_ML_MAX||!length||length>520||!m||!out)return false;
 w->stop=false;RtMlHdRow start;hd_init(&start);Hd h={w,m,ctx,k,length,n,out};
#ifdef RT_HD_ORACLE
 RtMlHdRow*final=&w->hd.cp[0];if(!hd_forward(&h,0,n,&start,final))return false;
 unsigned end=best_state(final->cost,RT_ML_HD);if(final->cost[end]==INF)return false;
 unsigned first=hd_rec(&h,0,n,&start,end,0);if(first==255u)return false;
#else
 /* The terminal forward sweep was previously thrown away, then all
    right-spine checkpoints recomputed. Record those same rows on the
    first sweep and start traceback from the rightmost leaf. No new
    trellis storage and no change to the path/tie convention. */
 unsigned mid[RT_ML_DEPTH],depth=0,lo=0;
 while(n-lo>RT_ML_LEAF){
  if(depth>=RT_ML_DEPTH)return false;
  lo=(lo+n)/2;mid[depth++]=lo;
 }
 RtMlHdRow*a=&w->hd.a,*b=&w->hd.b;*a=start;
 unsigned cp=0;
 for(unsigned t=0;t<n;t++){
  if(!hd_step(&h,t,a,b,0))return false;
  RtMlHdRow*z=a;a=b;b=z;
  if(cp<depth&&t+1==mid[cp]){w->hd.cp[cp]=*a;cp++;}
 }
 unsigned first=best_state(a->cost,RT_ML_HD);if(a->cost[first]==INF)return false;
 first=hd_rec(&h,lo,n,depth?&w->hd.cp[depth-1]:&start,first,depth);
 if(first==255u)return false;
 while(depth){
  --depth;
  unsigned left=depth?mid[depth-1]:0;
  first=hd_rec(&h,left,mid[depth],depth?&w->hd.cp[depth-1]:&start,first,depth+1);
  if(first==255u)return false;
 }
#endif
 unsigned st=ml_state[first];for(unsigned i=3;i-->0;){if(i<n)out[i]=(st&1u)?1:-1;st=0;}
 return true;
}
/* Integer model: Q4 observations, Q12 coefficients, Q10 gain.
 * Only two 7-term linear projections per symbol, not 128 5D dot products.
 * O(128) butterfly fill, then subtract row minimum (cost-invariant). */
void rt_ml_metric_penalty(int16_t gain,unsigned alpha,int32_t penalty[64]){
 for(unsigned j=0;j<64;j++){
  int64_t e=(int64_t)(256-alpha)*ml_e[j]+(int64_t)alpha*ml_f[j];
  penalty[j]=(int32_t)(e*gain*gain/(INT64_C(1)<<33));
 }
}
/* Frozen ml_h has max L1 norm 12957, so even full-scale int16 ADC
 * residuals fit a signed 32-bit dot (12957*32768 < INT32_MAX). */
#ifndef RT_HD_ORACLE
static inline int32_t full_dot(const int16_t*a,const int16_t*b){
 int32_t sum=0;
#if defined(__ARM_FEATURE_DSP) && defined(__GNUC__)
 for(unsigned i=0;i<4;i+=2){uint32_t x,y;memcpy(&x,a+i,4);memcpy(&y,b+i,4);__asm__ volatile("smlad %0, %1, %2, %0":"+r"(sum):"r"(x),"r"(y));}
 return sum
#if RT_ML_SPS == 5
 +(int32_t)a[4]*b[4]
#endif
 ;
#else
 for(unsigned i=0;i<RT_ML_SPS;i++)sum+=(int32_t)a[i]*b[i];
 return sum;
#endif
}
#endif
void rt_ml_metric_cached(const int16_t cur[RT_ML_SPS],const int16_t*prev,int16_t gain,unsigned alpha,const int32_t penalty[64],uint16_t out[128]){
#ifdef RT_HD_ORACLE
 int32_t y[RT_ML_SPS],z[RT_ML_SPS];
 for(unsigned i=0;i<RT_ML_SPS;i++){
  y[i]=cur[i];int32_t p=0;
  if(prev)for(unsigned j=0;j<RT_ML_SPS;j++)p+=(int32_t)prev[j]*ml_a[j][i];
  z[i]=y[i]*4096-p;
 }
 int32_t d[7],base=0;
 for(unsigned k=0;k<7;k++){
  int64_t a=0,b=0;for(unsigned i=0;i<RT_ML_SPS;i++){a+=(int64_t)y[i]*ml_h[k][i];b+=(int64_t)z[i]*ml_j[k][i];}
  /* Q16 dot -> Q7, including multiply by -2g and interpolation. */
  d[k]=(int32_t)(-2*(int64_t)gain*((256-alpha)*a*4096+alpha*b)/(INT64_C(1)<<39));
  base-=d[k];
 }
#else
 int32_t z[RT_ML_SPS];
 if(alpha)for(unsigned i=0;i<RT_ML_SPS;i++){
  int32_t p=0;if(prev)for(unsigned j=0;j<RT_ML_SPS;j++)p+=(int32_t)prev[j]*ml_a[j][i];
  z[i]=(int32_t)cur[i]*4096-p;
 }
 int32_t d[7],base=0;
 for(unsigned k=0;k<7;k++){
  int64_t a=full_dot(cur,ml_h[k]),b=0;
  if(alpha&&k<6)for(unsigned i=0;i<RT_ML_SPS;i++)b+=(int64_t)z[i]*ml_j[k][i];
  d[k]=(int32_t)(-2*(int64_t)gain*((256-alpha)*a*4096+alpha*b)/(INT64_C(1)<<39));
  base-=d[k];
 }
#endif
 int32_t row[128];row[0]=base;unsigned count=1;
 for(unsigned k=7;k-->0;){for(unsigned j=0;j<count;j++)row[count+j]=row[j]+2*d[k];count*=2;}
 int32_t best=INT32_MAX;
 for(unsigned j=0;j<64;j++){
  int32_t p=penalty[j];row[j]+=p;row[127-j]+=p;
  if(row[j]<best)best=row[j];
  if(row[127-j]<best)best=row[127-j];
 }
 for(unsigned j=0;j<128;j++){unsigned v=(unsigned)(row[j]-best);out[j]=(uint16_t)(v>CAP?CAP:v);}
}

void rt_ml_metric_row(const int16_t cur[RT_ML_SPS],const int16_t*prev,int16_t gain,unsigned alpha,uint16_t out[128]){
 int32_t penalty[64];rt_ml_metric_penalty(gain,alpha,penalty);
 rt_ml_metric_cached(cur,prev,gain,alpha,penalty,out);
}

void rt_ml_metric(void*ctx,unsigned t,uint16_t out[128]){
 const RtMlModel*m=ctx;rt_ml_metric_row(m->y[t],t?m->y[t-1]:0,m->gain_q10,m->alpha_q8,out);
}

