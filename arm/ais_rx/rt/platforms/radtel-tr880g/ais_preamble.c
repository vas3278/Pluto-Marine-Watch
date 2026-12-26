#include "ais_preamble.h"
#include "ais_mlse_model.h"
#include <string.h>
#if RT_ML_SPS == 4
#define PERIOD 263219
#define PRE_ENERGY 927378u
#define PRE_ERR_ENERGY 45808u
#define PRE_BOUND 47000u
#ifndef RT_PRE_DIRECT
static const int16_t periodic[4u*RT_ML_SPS]={-72,-92,-102,-97,-71,-28,20,60,93,117,128,123,98,56,12,-26};
#endif
#define PRE_LAST_CORRECTION 6
static const int16_t periodic_pt[4u*RT_ML_SPS]={-1245,-1551,-1650,-1504,-983,-240,526,1131,1610,1954,2072,1910,1400,684,-12,-602};
#else
#define PERIOD 328909
#define PRE_ENERGY 1172568u
#define PRE_ERR_ENERGY 58008u
#define PRE_BOUND 59000u
#ifndef RT_PRE_DIRECT
static const int16_t periodic[4u*RT_ML_SPS]={-72,-90,-102,-103,-95,-71,-38,1,39,67,93,113,126,129,121,98,65,30,-5,-34};
#endif
#define PRE_LAST_CORRECTION 15
static const int16_t periodic_pt[4u*RT_ML_SPS]={-1210,-1489,-1654,-1647,-1484,-1055,-478,156,748,1186,1570,1892,2059,2081,1886,1472,897,330,-216,-657};
#endif
#define PRE_N RT_ML_PRE_N
#define PRE_BUF (PRE_N+1u)
#define PRE_SKIP (24u*RT_ML_SPS)
#define PRE_PERIOD (4u*RT_ML_SPS)
#define Q 65536
static bool canceled(const RtMlInput*in){return in->cancel&&in->cancel(in->ctx);}
static bool fit_canceled(const RtMlInput*in){if(in->service)in->service(in->ctx);return canceled(in);}
static int32_t clamp(int32_t x,int32_t a,int32_t b){return x<a?a:x>b?b:x;}
/* A bounded local snapshot for the fractional-phase fit. The ring remains
 * protected/owned by the caller; no payload copy or second DMA buffer.
 * If a position lies outside the snapshot, use the original provider. */
#define FIT_CAP (48u*RT_ML_SPS+24u)
typedef struct {const RtMlInput*in;unsigned first,count;uint16_t adc[FIT_CAP];} PreFit;
static inline uint16_t fit_sample(const PreFit*r,unsigned i){
 return i-r->first<r->count?r->adc[i-r->first]:r->in->sample(r->in->ctx,i);
}
static void fit_snapshot(PreFit*r,unsigned bestpos){
 r->first=bestpos>8u*RT_ML_SPS+10u?bestpos-8u*RT_ML_SPS-10u:0;
 unsigned hi=bestpos+40u*RT_ML_SPS+12u;if(hi>r->in->count)hi=r->in->count;
 r->count=hi-r->first;
 for(unsigned i=0;i<r->count;i++)r->adc[i]=r->in->sample(r->in->ctx,r->first+i);
}
#ifndef RT_PRE_STRICT
/* End-of-preamble must break periodicity. The interval covers the
 * entire range of possible flag positions during +/-8 symbol sync.
 * Reject only very coherent continuation with all samples present:
 * sum of squared lag-period differences < 0.15 * centered energy.
 * Incomplete intervals are NOT evidence of a tone. */
static bool persistent_tone(const PreFit*r,unsigned peak){
 const unsigned before=8u*RT_ML_SPS,n=48u*RT_ML_SPS,lag=4u*RT_ML_SPS;
 if(peak<before)return false;
 unsigned lo=peak-before;
 if(lo<r->first||lo-r->first>r->count||n>r->count-(lo-r->first))return false;
 const uint16_t*x=r->adc+(lo-r->first);int64_t sum=0,xx=0,diff=0;
 for(unsigned i=0;i<n;i++){
  int32_t a=(int32_t)x[i]-2048;sum+=a;xx+=(int64_t)a*a;
  if(i>=lag){int32_t d=(int32_t)x[i]-x[i-lag];diff+=(int64_t)d*d;}
 }
 int64_t v=(int64_t)n*xx-sum*sum;
 return v>0&&diff*n*1000<150*v;
}
#endif
static inline void raw_row(const PreFit*r,unsigned t,int32_t st,int16_t out[RT_ML_SPS]){
 int32_t a=0,b=0;unsigned last=UINT32_MAX;
 for(unsigned k=0;k<RT_ML_SPS;k++){
  int32_t q=st+(int32_t)t*PERIOD+(int32_t)(2*k+1)*PERIOD/(2*RT_ML_SPS);
  if(q<=0){out[k]=(int16_t)(((int)fit_sample(r,0)-2048)*16);continue;}
  unsigned i=(unsigned)q>>16;
  if(i+1>=r->in->count){out[k]=(int16_t)(((int)fit_sample(r,r->in->count-1)-2048)*16);continue;}
  if(i!=last){a=last!=UINT32_MAX&&i==last+1?b:fit_sample(r,i);b=fit_sample(r,i+1);last=i;}
  out[k]=(int16_t)((a-2048)*16+(b-a)*(q&65535)/4096);
 }
}
static const uint8_t patterns[32]={115,102,76,25,51,102,76,25,51,102,76,25,51,102,76,25,51,102,76,25,51,102,76,24,48,96,64,0,1,2,5,11};
static unsigned preamble_score(int32_t xy,int32_t sum,int32_t xx,int32_t tt,unsigned minimum){
 int64_t den=((int64_t)PRE_N*xx-(int64_t)sum*sum)*tt;if(den<=0)return 0;
 uint64_t q=(uint64_t)(xy<0?-xy:xy);uint64_t scale=(uint64_t)den/(PRE_N*1000u);
 uint64_t square=q*q;
 /* Exact floor-division threshold test. Avoid a 64-bit variable divide
    on the overwhelming majority of noise positions (especially M4). */
 if(!scale||minimum>1000u||square<scale*minimum)return 0;
 uint64_t val=square/scale;return val>1000?1000:(unsigned)val;
}
unsigned rt_ml_preamble(const RtMlInput*in,unsigned pos,int*sign){
 if(!in||!in->sample||pos>=in->count||in->count-pos<PRE_N)return 0;
 int32_t xy=0,sum=0,xx=0,tt=0;
 for(unsigned j=0;j<PRE_N;j++){int32_t x=(int32_t)in->sample(in->ctx,pos+j)-2048,t=ml_preamble[j];xy+=x*t;sum+=x;xx+=x*x;tt+=t*t;}
 if(sign)*sign=xy<0?-1:1;
 return preamble_score(xy,sum,xx,tt,0);
}
#ifdef RT_PRE_PROFILE
RtPreProfile rt_pre_profile;
#define COUNT(field) (++rt_pre_profile.field)
#else
#define COUNT(field) ((void)0)
#endif
/* Dot product, dual 16-bit MAC on M4. Inputs and accumulator stay within
 * int32 range for the 12-bit ADC and the frozen coarse templates. */
static inline int32_t dot16(const int16_t*x,const int16_t*t,unsigned n){
 int32_t xy=0;
#if defined(__ARM_FEATURE_DSP) && defined(__GNUC__)
 for(unsigned j=0;j+1u<n;j+=2){
  uint32_t a,b;memcpy(&a,x+j,4);memcpy(&b,t+j,4);
  __asm__ volatile("smlad %0, %1, %2, %0":"+r"(xy):"r"(a),"r"(b));
 }
 if(n&1u)xy+=(int32_t)x[n-1u]*t[n-1u];
#else
 for(unsigned j=0;j<n;j++)xy+=(int32_t)x[j]*t[j];
#endif
 return xy;
}
#if defined(RT_ML_SCAN_CHECK) && !defined(RT_PRE_DIRECT)
/* Detect any change of the frozen template invalidating the proof. */
static void check_bound(void){
 static bool done;if(done)return;done=true;
 int32_t sum=0;uint64_t et=0,er=0;
 for(unsigned j=0;j<PRE_N;j++){
  int32_t t=ml_preamble[j];
  int32_t a=j<PRE_SKIP?periodic[j%PRE_PERIOD]:t;
  if(j==PRE_N-1u)a+=PRE_LAST_CORRECTION;
  int32_t r=t-a;sum+=r;et+=(int64_t)t*t;er+=(int64_t)r*r;
 }
 int64_t margin=(int64_t)(202*et/1000)-202-PRE_BOUND-er;
 if(sum||et!=PRE_ENERGY||er!=PRE_ERR_ENERGY||margin<=0||
    (uint64_t)(margin*margin)<4u*PRE_BOUND*er)__builtin_trap();
}
#endif
/* Exact same correlation, but only two new PA5 calls per adjacent
 * candidate. Duplicate a circular window for contiguous SIMD
 * reads; rolling sum/energy are integer-exact. No threshold changes. */
typedef RtPreCoarse PreScan;
static void preput(PreScan*c,unsigned i,int16_t x){c->v[i]=c->v[i+PRE_BUF]=x;}
#ifndef RT_PRE_DIRECT
static void phase_add(PreScan*c,unsigned i,int32_t dx){c->phase[i]=c->phase[i+PRE_PERIOD]=(int16_t)(c->phase[i]+dx);}
/* Projection onto a repeated 2.4 kHz period plus the exact flag template.
 * With sum(r)=0 for r=t-approx, Cauchy-Schwarz bounds the unseen dot:
 * |<x,t>| <= |<x,approx>| + sqrt((N*xx-sum^2)/N * ||r||^2).
 * PRE_BOUND is conservatively below
 * (sqrt(.202*||t||^2)-sqrt(||r||^2))^2. The margin also exceeds the
 * 202-unit integer score truncation when variance energy >= 1.
 * Therefore NO position with exact score >=202 can be skipped. */
static bool could_match(const PreScan*c,const int16_t*x){
 int64_t d=(int64_t)PRE_N*c->xx-(int64_t)c->sum*c->sum;
 if(d<=0)return false; /* same zero-variance result as exact score */
 if(d<PRE_N)return true; /* avoid integer-rounding corner at tiny variance */
 int32_t approx=dot16(c->phase+c->phase_offset,periodic,PRE_PERIOD)
   +dot16(x+PRE_SKIP,ml_preamble+PRE_SKIP,PRE_N-PRE_SKIP)
   +PRE_LAST_CORRECTION*(int32_t)x[PRE_N-1u];
 uint64_t mag=(uint64_t)(approx<0?-approx:approx);
 return mag*mag*PRE_N >= (uint64_t)PRE_BOUND*(uint64_t)d;
}
#endif
unsigned rt_pre_coarse_gated(RtPreCoarse*c,const RtMlInput*in,unsigned pos,unsigned minimum,unsigned*hint){
 if(!c->valid||pos!=c->pos+2u){
  c->offset=0;c->sum=c->xx=c->tt=0;
#if RT_ML_SPS==4
  c->train_sum=c->train_xx=0;
#endif
#ifndef RT_PRE_DIRECT
  memset(c->phase,0,sizeof c->phase);c->phase_offset=0;
#endif
  for(unsigned j=0;j<PRE_N;j++){
   int32_t x=(int32_t)in->sample(in->ctx,pos+j)-2048,t=ml_preamble[j];
   preput(c,j,(int16_t)x);c->sum+=x;c->xx+=x*x;c->tt+=t*t;
#ifndef RT_PRE_DIRECT
   if(j<PRE_SKIP){phase_add(c,j%PRE_PERIOD,x);
#if RT_ML_SPS==4
   c->train_sum+=x;c->train_xx+=x*x;
#endif
   }
#endif
  }
  c->valid=true;
 }else{
  unsigned i=c->offset,j=i+1u;
  int32_t old0=c->v[i],old1=c->v[j];
#ifndef RT_PRE_DIRECT
  unsigned pi=c->phase_offset;
#if RT_ML_SPS==4
  int32_t tr0=c->v[i+PRE_SKIP],tr1=c->v[i+PRE_SKIP+1u];
  c->train_sum+=tr0+tr1-old0-old1;c->train_xx+=tr0*tr0+tr1*tr1-old0*old0-old1*old1;
#endif
  phase_add(c,pi,c->v[i+PRE_SKIP]-old0);
  phase_add(c,pi+1u,c->v[i+PRE_SKIP+1u]-old1);
  c->phase_offset=pi+2u==PRE_PERIOD?0u:pi+2u;
#endif
  int32_t n0=(int32_t)in->sample(in->ctx,pos+PRE_N-2u)-2048;
  int32_t n1=(int32_t)in->sample(in->ctx,pos+PRE_N-1u)-2048;
  preput(c,i?i-1u:PRE_N,(int16_t)n0);preput(c,i,(int16_t)n1);
  c->sum+=n0+n1-old0-old1;c->xx+=n0*n0+n1*n1-old0*old0-old1*old1;
  c->offset=i+2u==PRE_BUF?0u:i+2u;
 }
 c->pos=pos;
#if RT_ML_SPS==4 && !defined(RT_PRE_DIRECT)
 if(hint){
  static const int16_t period[16]={-86,-106,-116,-111,-85,-42,6,46,79,103,114,109,84,42,-2,-35};
  int32_t d=dot16(c->phase+c->phase_offset,period,16);
  int64_t e=(int64_t)96*c->train_xx-(int64_t)c->train_sum*c->train_sum;
  uint64_t mag=(uint64_t)(d<0?-d:d);
  *hint=e>0&&mag*mag*960u>=(uint64_t)e*643956u;
  if(!*hint)return 0;
 }
#else
 (void)hint;
#endif
 if(minimum>1000u)return 0;
 const int16_t*x=c->v+c->offset;unsigned q=0;
 COUNT(positions);
#ifndef RT_PRE_DIRECT
 if(minimum>=202u&&!could_match(c,x)){COUNT(rejected);}
 else
#endif
 {
  COUNT(exact);
  int32_t xy=dot16(x,ml_preamble,PRE_N);
  q=preamble_score(xy,c->sum,c->xx,c->tt,minimum);
 }
#ifdef RT_ML_SCAN_CHECK
 /* Host oracle: check every candidate in the streaming test. */
 unsigned exact=rt_ml_preamble(in,pos,0);
 if(q!=(exact<minimum?0:exact))__builtin_trap();
#endif
 return q;
}
unsigned rt_pre_coarse(RtPreCoarse*c,const RtMlInput*in,unsigned pos,unsigned minimum){return rt_pre_coarse_gated(c,in,pos,minimum,0);}

static unsigned root64(uint64_t a){
 uint64_t x=0,b=UINT64_C(1)<<62;while(b>a)b>>=2;
 while(b){if(a>=x+b){a-=x+b;x=(x>>1)+b;}else x>>=1;b>>=2;}return (unsigned)x;
}
typedef struct {int64_t xx,tt,xt,x,t;unsigned n;} Moments;
static inline void add_row(Moments*m,const int16_t*row,const int16_t*t){
 for(unsigned k=0;k<RT_ML_SPS;k++){
  int32_t a=row[k]/8,b=t[k];m->x+=a;m->t+=b;
  m->xx+=(int64_t)a*a;m->tt+=(int64_t)b*b;m->xt+=(int64_t)a*b;
 }
 m->n+=RT_ML_SPS;
}
static Moments add_moments(Moments a,Moments b){
 return (Moments){a.xx+b.xx,a.tt+b.tt,a.xt+b.xt,a.x+b.x,a.t+b.t,a.n+b.n};
}
static int corr_moments(Moments m){
 if(!m.n)return 0;
 int64_t xx=m.xx-m.x*m.x/m.n,tt=m.tt-m.t*m.t/m.n,xt=m.xt-m.x*m.t/m.n;
 if(xx<=0||tt<=0)return 0;
 uint64_t den=(uint64_t)xx*(uint64_t)tt,dot=(uint64_t)(xt<0?-xt:xt);
 uint64_t div=den/1000000u;if(!div)return 0;uint64_t v=dot*dot/div;if(v>1000000)v=1000000;
 int score=(int)root64(v);return xt<0?-score:score;
}
static int corr_fit(PreFit*r,int32_t st,unsigned lo,unsigned hi,bool trained){
 Moments m={0};
 for(unsigned i=lo;i<hi;i++){int16_t row[RT_ML_SPS];raw_row(r,i,st,row);
  add_row(&m,row,trained?ml_pt+(i-8u)*RT_ML_SPS:ml_t[patterns[i-8u]]);
 }
 return corr_moments(m);
}
static unsigned magnitude(int a){return (unsigned)(a<0?-a:a);}
static unsigned sync_score(PreFit*r,int32_t st,int*sg,unsigned*tail,unsigned*full){
 /* Full and tail share interpolation and moments. Exact integer sums. */
 Moments a={0},b={0};
 for(unsigned i=8;i<40;i++){int16_t row[RT_ML_SPS];raw_row(r,i,st,row);
  add_row(i<22?&a:&b,row,ml_t[patterns[i-8u]]);
 }
 int c=corr_moments(add_moments(a,b)),k=corr_moments(b);
 *sg=k<0?-1:1;*tail=magnitude(k);*full=magnitude(c);
 return (c<0)!=(k<0)?0:(3u*(*full)+7u*(*tail))/10u;
}
/* Estimate the detector hand-off from the known waveform, not the payload.
 * Q10 gain is unclipped magnitude in the RSSE waveform units.
 * DC is Q4 relative to the ADC midpoint, signed. Training/flag coherence
 * are signed relative to the chosen polarity; negative = inconsistency. */
static void handoff(PreFit*r,int32_t st,int polarity,RtMlCandidate*out){
 Moments train={0},flag={0},tone={0};
 for(unsigned i=8;i<40;i++){int16_t row[RT_ML_SPS];raw_row(r,i,st,row);
  add_row(i<32?&train:&flag,row,ml_pt+(i-8u)*RT_ML_SPS);
  if(i>=32)add_row(&tone,row,periodic_pt+((i-32u)%4u)*RT_ML_SPS);
 }
 out->training=(int16_t)(polarity*corr_moments(train));
 out->flag=(int16_t)(polarity*corr_moments(flag));
 out->continuation=(int16_t)(polarity*corr_moments(tone));
 Moments m=add_moments(train,flag);
 int64_t tvar=(int64_t)m.n*m.tt-m.t*m.t,dot=(int64_t)m.n*m.xt-m.x*m.t;
 int64_t gain=tvar?dot*131072/tvar:0;
 out->gain_q10=(uint32_t)(gain<0?-gain:gain);
 int64_t dc=(m.x*131072-gain*m.t)/(16384*(int64_t)m.n);
 out->dc_q4=(int16_t)clamp((int32_t)dc,-32768,32767);
 int64_t tv=(int64_t)train.n*train.tt-train.t*train.t;
 int64_t fv=(int64_t)flag.n*flag.tt-flag.t*flag.t;
 int64_t tg=tv?((int64_t)train.n*train.xt-train.x*train.t)*131072/tv:0;
 int64_t fg=fv?((int64_t)flag.n*flag.xt-flag.x*flag.t)*131072/fv:0;
 tg*=polarity;fg*=polarity;
 out->strong=out->training>=750&&out->flag>=750&&tg>0&&fg*2>=tg&&fg<=2*tg;
}
/* Refine a localized training+flag peak, without searching another
 * position. The block detector and the original scanner share this fit. */
bool rt_pre_refine(const RtMlInput*in,unsigned bestpos,unsigned best,RtMlCandidate*out){
 if(!in||!out||bestpos>=in->count||in->count-bestpos<PRE_N||in->count>32000u)return false;
  PreFit r={.in=in};
  fit_snapshot(&r,bestpos);if(fit_canceled(in))return false;
#ifndef RT_PRE_STRICT
  if(in->pre_fast&&persistent_tone(&r,bestpos)){COUNT(early_tone_rejected);return false;}
#endif
  COUNT(fits);
  int32_t base=(int32_t)bestpos*Q-8*PERIOD;
  int32_t st=base;int val=0;
  /* Coarse half-sample search followed by fine eighth-sample search
   * around the winning cell. The full grid remains the exclusive oracle. */
  int step=in->coarse_phase?4:1,bestj=0;
  for(int j=-16;j<=16;j+=step){
   if(fit_canceled(in))return false;
   int c=corr_fit(&r,base+j*(Q/8),8,40,true);
   if(magnitude(c)>magnitude(val)){val=c;bestj=j;}
  }
  if(step>1){
   int center=bestj;
   for(int j=clamp(center-3,-16,16);j<=clamp(center+3,-16,16);j++){
    if(j==center)continue;
    if(fit_canceled(in))return false;
    int c=corr_fit(&r,base+j*(Q/8),8,40,true);
    if(magnitude(c)>magnitude(val)||(magnitude(c)==magnitude(val)&&j<bestj)){val=c;bestj=j;}
   }
  }
  st=base+bestj*(Q/8);
  if(magnitude(val)<650u)return false;
  const int32_t original=st;int sg=val<0?-1:1,bsign=sg,ss;unsigned tail,full;
  unsigned top=sync_score(&r,st,&ss,&tail,&full);bool moved=false;
  for(int j=-8;j<=8;j++){
   if(fit_canceled(in))return false;
   int32_t s=original+j*PERIOD;if(s<0||s+40*PERIOD>=(int32_t)in->count*Q)continue;
   unsigned v=sync_score(&r,s,&ss,&tail,&full);
   if(tail>=670u&&full>=350u&&v>top+100u){top=v;st=s;bsign=ss;moved=true;}
  }
  if(moved){int32_t prior=st;for(int j=-12;j<=12;j++){if(fit_canceled(in))return false;int32_t s=prior+j*(Q/8);unsigned v=sync_score(&r,s,&ss,&tail,&full);if(v>top){top=v;st=s;bsign=ss;}}}
  out->start_q16=st;out->polarity=(int8_t)bsign;out->correlation=(uint16_t)magnitude(val);out->coarse_score=(uint16_t)best;out->coarse_pos=bestpos;out->sync_quality=(uint16_t)top;handoff(&r,st,bsign,out);
#ifndef RT_PRE_STRICT
  /* The measured flag must not be better explained by continued
   * training. A pure coherent 2.4 kHz tone is not an AIS preamble. */
  if(in->pre_fast&&out->continuation>=900&&out->flag<650){COUNT(tone_rejected);return false;}
#endif
  return !fit_canceled(in);
}
bool rt_ml_next_range(const RtMlInput*in,unsigned*cursor,unsigned limit,unsigned look,RtMlCandidate*out){
 if(!in||!cursor||!out||in->count<PRE_N||in->count>32000u)return false;
 if(!in->pre_fast&&in->count<140u*RT_ML_SPS)return false;
 if(limit>in->count-PRE_N)limit=in->count-PRE_N;
 if(look>in->count-PRE_N)look=in->count-PRE_N;
 if(look<limit)look=limit;
 unsigned pos=*cursor;if(pos>=limit)return false;
#if defined(RT_ML_SCAN_CHECK) && !defined(RT_PRE_DIRECT)
 check_bound();
#endif
 PreScan cache={0};
 while(pos<limit){
  if(canceled(in)){*cursor=pos;return false;}
  unsigned q=rt_pre_coarse(&cache,in,pos,202u);if(q<202u){pos+=2;continue;}
  unsigned bestpos=pos,best=q;
  /* Non-max suppression within 24 symbols; only one physical training
   * burst can own the following window. The PA5 stream itself is retained. */
  unsigned p=pos+2;
  for(;p<look&&p-bestpos<PRE_SKIP;p+=2){
   if(canceled(in)){*cursor=pos;return false;}q=rt_pre_coarse(&cache,in,p,best+1u);if(q>best){best=q;bestpos=p;}
  }
  /* At a streaming boundary, don't commit an early periodic sidelobe
   * before the final flag has had a full non-max lookahead. */
  if(in->pre_fast&&look>limit&&p-bestpos<PRE_SKIP){*cursor=pos;return false;}
  pos=bestpos+PRE_SKIP;
#ifndef RT_PRE_STRICT
  /* The broad initial search does not change. On the shared fast path,
   * low maxima are not promoted to a full fractional/sync fit. The
   * exhaustive policy remains available via !pre_fast or RT_PRE_STRICT. */
  if(in->pre_fast&&best<300u){COUNT(low_peaks);continue;}
#endif
  if(rt_pre_refine(in,bestpos,best,out)){*cursor=pos;return true;}
  if(canceled(in)){*cursor=pos;return false;}
 }
 *cursor=limit;return false;
}

bool rt_ml_next(const RtMlInput*in,unsigned*cursor,unsigned limit,RtMlCandidate*out){return rt_ml_next_range(in,cursor,limit,limit,out);}

#if RT_ML_SPS == 4
/* Independent physical consistency check of the SIX training periods and
 * the flag. Fixed-point, evaluated only on a localized full-waveform peak.
 * The thresholds are experimental, not part of the exhaustive oracle. */
#include "ais_preamble_block.h"
static int64_t pre_gain(Moments m){
 int64_t tv=(int64_t)m.n*m.tt-m.t*m.t;
 return tv?((int64_t)m.n*m.xt-m.x*m.t)*131072/tv:0;
}
static void insert_i32(int32_t*a,unsigned n,int32_t v){
 while(n&&a[n-1]>v){a[n]=a[n-1];n--;}a[n]=v;
}
bool rt_pre_block_quality(const RtMlInput*in,const RtMlCandidate*c){
 PreFit r={.in=in};fit_snapshot(&r,c->coarse_pos);
 Moments cycles[6]={{0}},tr={0},fl={0};
 for(unsigned t=8;t<40;t++){
  int16_t row[RT_ML_SPS];raw_row(&r,t,c->start_q16,row);
  add_row(t<32?&tr:&fl,row,ml_pt+(t-8u)*RT_ML_SPS);
  if(t<32)add_row(cycles+(t-8u)/4u,row,periodic_pt+((t-8u)%4u)*RT_ML_SPS);
 }
 int32_t cs[6],gs[6];unsigned ng=0;int sum=0;
 for(unsigned i=0;i<6;i++){
  int q=c->polarity*corr_moments(cycles[i]);sum+=q;insert_i32(cs,i,q);
  int64_t g=c->polarity*pre_gain(cycles[i]);
  if(q>=650&&g>0&&g<=INT32_MAX)insert_i32(gs,ng++,(int32_t)g);
 }
 if(sum<3720||cs[2]+cs[3]+cs[4]+cs[5]<3240||cs[2]<710||ng<4)return false;
 bool consistent=false;
 for(unsigned i=0;i+3<ng;i++)
  if(10*((int64_t)gs[i+3]-gs[i])<=4*((int64_t)gs[i+1]+gs[i+2]))consistent=true;
 if(!consistent)return false;
 int64_t tg=c->polarity*pre_gain(tr),fg=c->polarity*pre_gain(fl);
 if(tg<=0||fg*100<18*tg||fg*100>190*tg)return false;
 int hi=c->training>c->flag?c->training:c->flag,lo=c->training<c->flag?c->training:c->flag;
 if(hi<660||(lo<590&&hi<770))return false;
 /* Flag must depart from the periodic training, with compatible
  * gain/DC. Allow large residuals: weak reference flags exist. */
 int64_t gain=pre_gain(tr),dc=(tr.x*131072-gain*tr.t)/(131072*tr.n);
 int64_t tv=tr.xx-tr.x*tr.x/tr.n,err=0,ps=0,px=0;
 for(unsigned t=32;t<40;t++){
  int16_t row[RT_ML_SPS];raw_row(&r,t,c->start_q16,row);
  for(unsigned k=0;k<RT_ML_SPS;k++){
   int64_t x=row[k]/8-dc,d=x-gain*ml_pt[(t-8u)*RT_ML_SPS+k]/131072;
   err+=d*d;
   if(t>=33&&t<38){ps+=x;px+=x*x;}
  }
 }
 if(tv<=0||err*tr.n*100>185*32*tv)return false;
 ps*=-c->polarity;
 if(ps<=0||ps*ps*tr.n*10000<64*400*tv)return false;
 if((px-ps*ps/20)*tr.n*4>9*20*tv)return false;
 return true;
}
#endif
