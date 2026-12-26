#include "ais_mlse_packet.h"
#include "ais_mlse_model.h"
#include <string.h>
#if RT_ML_SPS == 4
#define PERIOD 263219
#define PHASE_MAX 78643
#define PERIOD_MAX 1049
#else
#define PERIOD 328909
#define PHASE_MAX 98304
#define PERIOD_MAX 1311
#endif
#define Q 65536
#define MAXG 6u
_Static_assert(sizeof(RtMlPacketWork)<=9400u,"packet scratch exceeds recorder union budget");
typedef struct {
 RtMlPacketWork*w;const RtMlInput*in;unsigned n;
 int32_t start,period;int16_t gain;unsigned alpha;uint8_t input_shift;
 unsigned tags[2];int16_t cache[2][RT_ML_SPS];
} Rx;
static bool canceled(const RtMlInput*in){return in->cancel&&in->cancel(in->ctx);}
static int32_t clamp(int32_t x,int32_t a,int32_t b){return x<a?a:x>b?b:x;}
static float clip(float x,float lo,float hi){return x<lo?lo:x>hi?hi:x;}
/* Adjacent interpolation points normally share one ADC sample.
 * Read it once per row; the input window is immutable while protected. */
static inline void row_offsets(int32_t p,int32_t offset[RT_ML_SPS]){
 for(unsigned k=0;k<RT_ML_SPS;k++)offset[k]=(int32_t)(2*k+1)*p/(2*RT_ML_SPS);
}
/* Division by powers of two truncates towards zero on either sign,
 * matching the original interpolator; no dynamic signed divide on M4. */
static inline int32_t div_pow2(int32_t v,unsigned sh){return v<0?-((-v)>>sh):v>>sh;}
static void raw_row_at(const Rx*r,int32_t base,const int32_t offset[RT_ML_SPS],int16_t out[RT_ML_SPS]){
 int32_t a=0,b=0;unsigned last=UINT32_MAX,sh=r->input_shift;
 for(unsigned k=0;k<RT_ML_SPS;k++){
  int32_t q=base+offset[k];
  if(q<=0){out[k]=(int16_t)(div_pow2(((int)r->in->sample(r->in->ctx,0)-2048)*16,sh));continue;}
  unsigned i=(unsigned)q>>16;
  if(i+1>=r->in->count){out[k]=(int16_t)(div_pow2(((int)r->in->sample(r->in->ctx,r->in->count-1)-2048)*16,sh));continue;}
  if(i!=last){
   a=last!=UINT32_MAX&&i==last+1?b:r->in->sample(r->in->ctx,i);
   b=r->in->sample(r->in->ctx,i+1);last=i;
  }
  /* Interpolation and normalization share one Q4 division. With shift=0
   * the arithmetic is identical to the existing decoder. */
  out[k]=(int16_t)(sh?div_pow2((a-2048)*16,sh)+div_pow2((b-a)*(q&65535),12u+sh):(a-2048)*16+(b-a)*(q&65535)/4096);
 }
}
static void raw_row(const Rx*r,unsigned t,int32_t st,int32_t p,int16_t out[RT_ML_SPS]){
 int32_t offset[RT_ML_SPS];row_offsets(p,offset);raw_row_at(r,st+(int32_t)t*p,offset,out);
}
static unsigned pattern(unsigned t){
 unsigned s=0;for(int k=-3;k<=3;k++){unsigned i=(unsigned)clamp((int)t+k,0,42);s=(s<<1)|(ml_known[i]>0);}return s;
}
static void model_changed(Rx*r){
 r->tags[0]=r->tags[1]=RT_ML_MAX;
 rt_ml_metric_penalty(r->gain,r->alpha,r->w->penalty);
}
static const int16_t* observation(Rx*r,unsigned t){
 unsigned slot=t&1u;
 if(r->tags[slot]!=t){
  raw_row(r,t,r->start,r->period,r->cache[slot]);
  for(unsigned k=0;k<RT_ML_SPS;k++)r->cache[slot][k]=(int16_t)clamp(r->cache[slot][k]-r->w->dc[t],-32768,32767);
  r->tags[slot]=t;
 }
 return r->cache[slot];
}
static void metric(void*c,unsigned t,uint16_t out[128]){
 Rx*r=c;
 if(r->in->service)r->in->service(r->in->ctx);
 if(canceled(r->in)){r->w->trellis.stop=true;return;}
 const int16_t*y=observation(r,t),*prev=t?observation(r,t-1):0;
 if(canceled(r->in)){r->w->trellis.stop=true;return;}
 rt_ml_metric_cached(y,prev,r->gain,r->alpha,r->w->penalty,out);
}
static void expect(void*c,unsigned t,const int16_t m[RT_ML_SPS],const uint16_t s[RT_ML_SPS]){
 Rx*r=c;RtMlWork*w=&r->w->trellis;int32_t v=0;
 for(unsigned k=0;k<RT_ML_SPS;k++){
  if(r->n<=300){
#ifdef RT_HD_ORACLE
   w->soft.precise_mean[t][k]=m[k];
#else
   /* Only the Q4 value is consumed by fitting; quantize once. */
   int v=m[k];w->soft.precise_mean[t][k]=(int16_t)((v+(v>=0?8:-8))/16);
#endif
  }
  else w->soft.mean[t][k]=(int8_t)clamp((m[k]+(m[k]>=0?16:-16))/32,-127,127);
  int32_t d=(int32_t)s[k]*4096-(int32_t)m[k]*m[k];if(d>0)v+=d;
 }
 if(r->n<=300)w->soft.precise_variance[t]=(uint16_t)clamp((v+2048)/4096,0,65535);
 else w->soft.variance[t]=(uint8_t)clamp((v+32768)/65536,0,255);
}
static int32_t mean_q4(const Rx*r,unsigned t,unsigned k){
 const RtMlWork*w=&r->w->trellis;
 if(r->n>300)return (int32_t)w->soft.mean[t][k]*2;
 int v=w->soft.precise_mean[t][k];
#ifdef RT_HD_ORACLE
 return (v+(v>=0?8:-8))/16;
#else
 return v;
#endif
}
static unsigned var_q8(const Rx*r,unsigned t){
 const RtMlWork*w=&r->w->trellis;
 return r->n<=300?(unsigned)w->soft.precise_variance[t]*16u:(unsigned)w->soft.variance[t]*256u;
}
/* Three centered box passes approximate Gaussian sigma=8 symbols; the
 * ring preserves the unmodified input as outputs overwrite it. */
static void smooth(int16_t*a,unsigned n){
 static const unsigned radii[3]={7,7,8};
 if(!n)return;
 for(unsigned pass=0;pass<3;pass++){
  unsigned rad=radii[pass],width=2*rad+1;int16_t ring[19];int32_t sum=0;
  for(unsigned j=0;j<width;j++){int z=(int)j-(int)rad;ring[j]=a[clamp(z,0,(int)n-1)];sum+=ring[j];}
  unsigned pos=0;
  for(unsigned t=0;t<n;t++){
   int16_t v=a[clamp((int)t+(int)rad+1,0,(int)n-1)];
   /* At the right edge, the last source may already have been overwritten
    * only when t==n-1; no further output depends on that read. */
   a[t]=(int16_t)((sum+(sum>=0?(int)width/2:-(int)width/2))/(int)width);sum+=v-ring[pos];ring[pos]=v;pos=(pos+1u)%width;
  }
 }
}
static unsigned header(const int8_t*a,unsigned n){
 unsigned out=0,count=0,ones=0;
 for(unsigned i=40;i<n&&count<8;i++){unsigned b=a[i]==a[i-1];if(ones==5){if(b)return 0;ones=0;continue;}out|=b<<count++;ones=b?ones+1:0;}
 return count==8?out>>2:0;
}
static unsigned len_for(unsigned type){
 switch(type){case 1:case 2:case 3:case 18:return 184;case 5:return 440;case 10:return 88;case 19:return 328;case 27:return 112;default:return 0;}
}
static uint16_t crc(const uint8_t*p,unsigned n){
 uint16_t c=0xffff;for(unsigned i=0;i<n;i++){c^=p[i];for(unsigned j=0;j<8;j++)c=(uint16_t)((c>>1)^((c&1u)?0x8408u:0));}return (uint16_t)~c;
}
static bool frame(const int8_t*a,unsigned n,RtMlPacket*out){
 unsigned shift=0,start=0;bool flag=false;
 for(unsigned i=1;i<n;i++){
  shift=((shift<<1)|(a[i]==a[i-1]))&255u;if(shift!=0x7e)continue;
  if(flag&&i>start+8u){
   unsigned bits=0,ones=0;uint8_t buf[80]={0};bool ok=true;
   for(unsigned j=start+1;j<=i-8u;j++){unsigned b=a[j]==a[j-1];if(ones==5){if(b){ok=false;break;}ones=0;continue;}if(bits>=640){ok=false;break;}buf[bits>>3]|=(uint8_t)(b<<(bits&7u));bits++;ones=b?ones+1:0;}
   unsigned bytes=bits/8;
   if(ok&&ones!=5&&bits>=56&&!(bits&7u)&&start==39u){
    if(crc(buf,bytes-2)==(uint16_t)(buf[bytes-2]|(buf[bytes-1]<<8))){memcpy(out->raw,buf,bytes);out->bytes=(uint8_t)bytes;return true;}
    out->fcs_bad=true;
   }
  }
  flag=true;start=i;
 }
 return false;
}
typedef struct {int64_t yy,yz,zz,var;unsigned count;} Moment;
typedef struct {Rx*r;unsigned end,groups;float weight[MAXG];} Fit;
#if defined(RT_HD_ORACLE) || defined(RT_RS_TEST)
static void moments_reference(Fit*f,int32_t st,int32_t period,Moment out[MAXG]){
 Rx*r=f->r;RtMlWork*w=&r->w->trellis;int16_t*ys=w->soft.fit.ys,*zs=w->soft.fit.zs;
 for(unsigned t=8;t<f->end;t++){
  int16_t row[RT_ML_SPS];raw_row(r,t,st,period,row);int32_t y=0;
  for(unsigned k=0;k<RT_ML_SPS;k++)y+=row[k];
  ys[t-8]=(int16_t)(y/RT_ML_SPS);
 }
 smooth(ys,f->end-8);
 memset(out,0,sizeof(Moment)*MAXG);
 for(unsigned t=8;t<f->end;t++){
  unsigned g=(t-8)*f->groups/(f->end-8);Moment*m=&out[g];m->count+=RT_ML_SPS;
  m->var+=var_q8(r,t);
  int16_t row[RT_ML_SPS];raw_row(r,t,st,period,row);
  for(unsigned k=0;k<RT_ML_SPS;k++){
   int32_t y=row[k]-ys[t-8],z=mean_q4(r,t,k)-zs[t-8];
   m->yy+=(int64_t)y*y;m->yz+=(int64_t)y*z;m->zz+=(int64_t)z*z;
  }
 }
}
#endif
#ifdef RT_HD_ORACLE
#define moments moments_reference
#else
/* Centered, edge-replicated box filter, identical integer rounding to
 * smooth(). The three stages emit one value with total delay 7+7+8. */
static bool fit_box(RtMlFitBox*b,int16_t x,int16_t*out){
 unsigned width=2u*b->rad+1u;
 if(!b->have){
  b->have=b->rad;b->sum=(int32_t)x*b->rad;
  for(unsigned j=0;j<b->rad;j++)b->ring[j]=x;
 }
 b->last=x;
 if(b->have<width){b->ring[b->have++]=x;b->sum+=x;if(b->have<width)return false;}
 else {b->sum+=x-b->ring[b->pos];b->ring[b->pos]=x;if(++b->pos==width)b->pos=0;}
 *out=(int16_t)((b->sum+(b->sum>=0?(int)width/2:-(int)width/2))/(int)width);
 return true;
}
static void fit_feed(RtMlFitSmooth*s,Moment out[MAXG],unsigned span,unsigned groups,unsigned stage,int16_t v){
 for(;stage<3;stage++)if(!fit_box(&s->box[stage],v,&v))return;
 unsigned t=s->emitted++,slot=t%(RT_ML_FIT_LAG+1u);
 while(t*groups>=s->next){s->group++;s->next+=span;}
 Moment*m=&out[s->group];
 m->yy+=(int64_t)RT_ML_SPS*v*v-2*(int64_t)v*s->sum_y[slot];
 m->yz-=(int64_t)v*s->sum_z[slot];
}
static void moments(Fit*f,int32_t st,int32_t period,Moment out[MAXG]){
 Rx*r=f->r;RtMlWork*w=&r->w->trellis;
 const int16_t*zs=w->soft.fit.zs;
 RtMlFitSmooth*s=&w->soft.fit.stream;memset(s,0,sizeof *s);
 s->box[0].rad=s->box[1].rad=7;s->box[2].rad=8;
 unsigned span=f->end-8,g=0,next=span;s->next=span;
 int32_t offset[RT_ML_SPS];row_offsets(period,offset);
 memset(out,0,sizeof(Moment)*MAXG);
 for(unsigned t=0;t<span;t++){
  while(t*f->groups>=next){g++;next+=span;}
  Moment*m=&out[g];m->count+=RT_ML_SPS;m->var+=var_q8(r,t+8);
  int16_t row[RT_ML_SPS];raw_row_at(r,st+(int32_t)(t+8)*period,offset,row);
  int32_t sy=0,sz=0;
  for(unsigned k=0;k<RT_ML_SPS;k++){
   int32_t y=row[k],z=mean_q4(r,t+8,k)-zs[t];
   sy+=y;sz+=z;m->yy+=(int64_t)y*y;m->yz+=(int64_t)y*z;m->zz+=(int64_t)z*z;
  }
  unsigned slot=t%(RT_ML_FIT_LAG+1u);s->sum_y[slot]=sy;s->sum_z[slot]=sz;
  fit_feed(s,out,span,f->groups,0,(int16_t)(sy/RT_ML_SPS));
 }
 for(unsigned i=0;i<3;i++)for(unsigned j=0;j<s->box[i].rad;j++)
  fit_feed(s,out,span,f->groups,i,s->box[i].last);
 /* Exactly span outputs; the expanded quadratic has the same integer
    moments as subtracting the smoothed DC from each observation sample. */
}
#ifdef RT_RS_TEST
#include <assert.h>
static uint16_t fit_test_sample(void*c,unsigned i){return ((const uint16_t*)c)[i];}
static uint32_t fit_test_random(uint32_t*s){return *s=*s*1664525u+1013904223u;}
void rt_ml_fit_selftest(void){
 static RtMlPacketWork w;static uint16_t adc[3200];uint32_t rng=0x94cba371u;
 RtMlInput in={.sample=fit_test_sample,.ctx=adc,.count=3200};
 Rx r={.w=&w,.in=&in};
 for(unsigned trial=0;trial<1000;trial++){
  r.n=130u+fit_test_random(&rng)%471u;
  unsigned end=130u+fit_test_random(&rng)%(r.n-129u);
  Fit f={&r,end,2u+fit_test_random(&rng)%5u,{0}};
  for(unsigned i=0;i<3200;i++)adc[i]=(uint16_t)(fit_test_random(&rng)>>20);
  for(unsigned t=0;t<r.n;t++){
   int32_t z=0;
   for(unsigned k=0;k<RT_ML_SPS;k++){
    int v=r.n<=300?(int)(fit_test_random(&rng)>>20)-2048:(int)(fit_test_random(&rng)>>24)-128;
    if(r.n<=300)w.trellis.soft.precise_mean[t][k]=(int16_t)v;
    else w.trellis.soft.mean[t][k]=(int8_t)v;
    z+=mean_q4(&r,t,k);
   }
   if(t>=8)w.trellis.soft.fit.zs[t-8]=(int16_t)(z/RT_ML_SPS);
   if(r.n<=300)w.trellis.soft.precise_variance[t]=(uint16_t)fit_test_random(&rng);
   else w.trellis.soft.variance[t]=(uint8_t)fit_test_random(&rng);
  }
  smooth(w.trellis.soft.fit.zs,end-8);
  int32_t st=(int32_t)(fit_test_random(&rng)%2000000u)-1000000;
  int32_t p=PERIOD+(int32_t)(fit_test_random(&rng)%2623u)-1311;
  Moment a[MAXG],b[MAXG];moments_reference(&f,st,p,a);moments(&f,st,p,b);
  assert(w.trellis.soft.fit.stream.emitted==end-8);
  for(unsigned g=0;g<MAXG;g++)assert(a[g].yy==b[g].yy&&a[g].yz==b[g].yz&&a[g].zz==b[g].zz&&a[g].var==b[g].var&&a[g].count==b[g].count);
 }
}
#endif
#endif
static float quality(const Moment*m,float g){return ((float)m->yy-2*g*(float)m->yz+g*g*(float)m->zz)/(256.f*(float)m->count);}
static void weights(Fit*f,const Moment m[MAXG],float g){
 float sort[MAXG],q[MAXG];
 for(unsigned j=0;j<f->groups;j++){q[j]=quality(&m[j],g);sort[j]=q[j];for(unsigned k=j;k&&sort[k]<sort[k-1];k--){float x=sort[k];sort[k]=sort[k-1];sort[k-1]=x;}}
 float index=(f->groups-1)*.35f;unsigned i=(unsigned)index;
 float base=sort[i]+(i+1<f->groups?(index-i)*(sort[i+1]-sort[i]):0);if(base<1)base=1;
 for(unsigned j=0;j<f->groups;j++){float x=base/(q[j]>1?q[j]:1);f->weight[j]=x>=1?1:x*x;}
}
static float score(Fit*f,int32_t st,int32_t p,float gain){
 Moment m[MAXG];moments(f,st,p,m);float v=0;
 for(unsigned j=0;j<f->groups;j++)v+=f->weight[j]*((float)m[j].yy-2*gain*(float)m[j].yz+gain*gain*(float)(m[j].zz+m[j].var));
 return v;
}
/* Bounded 1D search, two passes per parameter. Fixed total comparisons.
 * Phase range +/-1.5 samples, period range +/-0.02 samples; no CRC search. */
static float line_score(Fit*f,int32_t anchor,int32_t fixed,int32_t x,bool phase,float g){
 if(phase)return score(f,anchor+x,fixed,g);
 int32_t p=anchor+x;unsigned middle=(f->end+8u)/2u;
 return score(f,fixed-(int32_t)middle*p,p,g);
}
static int32_t search(Fit*f,int32_t anchor,int32_t fixed,int32_t lo,int32_t hi,bool phase,float g){
 if(hi<=lo)return lo;
 int32_t a=lo,b=hi,x=a+(b-a)*382/1000,y=b-(b-a)*382/1000;
 float u=line_score(f,anchor,fixed,x,phase,g),v=line_score(f,anchor,fixed,y,phase,g);
 for(unsigned i=0;i<9;i++){
  if(canceled(f->r->in))return x;
  if(u<v){b=y;y=x;v=u;x=a+(b-a)*382/1000;u=line_score(f,anchor,fixed,x,phase,g);}
  else {a=x;x=y;u=v;y=b-(b-a)*382/1000;v=line_score(f,anchor,fixed,y,phase,g);}
 }
 return u<v?x:y;
}
static int32_t fast_search(Fit*f,int32_t anchor,int32_t fixed,int32_t lo,int32_t hi,bool phase,float g){
 if(hi<=lo)return lo;
 int32_t m=lo+(hi-lo)/2,d=(hi-lo)/3;if(d<1)return m;
 int32_t x=m-d,y=m+d;
 float u=line_score(f,anchor,fixed,x,phase,g),v=line_score(f,anchor,fixed,m,phase,g),w=line_score(f,anchor,fixed,y,phase,g);
 int32_t best=m;float bv=v;
 if(u<bv){best=x;bv=u;}if(w<bv){best=y;bv=w;}
 float c=u+w-2*v;
 int32_t p=c>0?m+(int32_t)clip(.5f*d*(u-w)/c,(float)(lo-m),(float)(hi-m)):best;
 if(!canceled(f->r->in)&&p!=best&&line_score(f,anchor,fixed,p,phase,g)<bv)best=p;
 return best;
}
static float fit_gain(Fit*f,Moment m[MAXG],int sign,unsigned it){
 float local[MAXG],total=0;unsigned order[MAXG];float yz=0,zz=0;
 for(unsigned j=0;j<f->groups;j++){
  local[j]=sign*(float)m[j].yz/(float)(m[j].zz+m[j].var+1);
  order[j]=j;for(unsigned k=j;k&&local[order[k]]<local[order[k-1]];k--){unsigned x=order[k];order[k]=order[k-1];order[k-1]=x;}
  total+=f->weight[j];yz+=f->weight[j]*(float)m[j].yz;zz+=f->weight[j]*(float)(m[j].zz+m[j].var);
 }
 float sum=0,med=0;for(unsigned j=0;j<f->groups;j++){sum+=f->weight[order[j]];med=local[order[j]];if(sum>=total*.5f)break;}
 float hi=local[order[f->groups-1]],lo=local[order[0]],spread=lo/(hi>.1f?hi:.1f);
 return sign*clip(!it||spread<.82f?med:sign*yz/(zz>1?zz:1),.2f,2.f);
}
static void init(Rx*r,int sign){
 int64_t xy=0,xx=0,x=0,y=0;
 for(unsigned t=8;t<40;t++){int16_t row[RT_ML_SPS];raw_row(r,t,r->start,r->period,row);unsigned pat=pattern(t);for(unsigned k=0;k<RT_ML_SPS;k++){int32_t a=ml_t[pat][k],b=row[k];x+=a;y+=b;xy+=(int64_t)a*b;xx+=(int64_t)a*a;}}
 float gain=16.f*((float)((32*RT_ML_SPS)*xy-x*y)/(float)((32*RT_ML_SPS)*xx-x*x));
 /* Calibrate once using the known training sequence, independently of
  * the decoded bits and CRC. Keep scale fixed throughout the packet. */
 while(sign*gain>1.7f&&r->input_shift<7u){gain*=.5f;r->input_shift++;}
 r->gain=(int16_t)(sign*clip(sign*gain,.2f,2.f)*1024);
 unsigned n=r->n<200?r->n:200,num=n-40;int16_t*a=r->w->dc;
 for(unsigned t=40;t<n;t++){int32_t d=0;int16_t row[RT_ML_SPS];raw_row(r,t,r->start,r->period,row);for(unsigned k=0;k<RT_ML_SPS;k++)d+=row[k];int16_t v=(int16_t)(d/RT_ML_SPS);unsigned j=t-40;while(j&&a[j-1]>v){a[j]=a[j-1];j--;}a[j]=v;}
 int16_t dc=a[num/2];for(unsigned t=0;t<r->n;t++)a[t]=dc;
}
/* Reduced-state sequence estimation: active four-symbol model, two
 * older symbols from the survivor, marginalize the weakest future tap.
 * Eight states/16 transitions; full model is reserved for widening. */
#define RS_BITS 3u
#define RS_STATES RT_RS_STATES
#define RS_MASK (RS_STATES-1u)
#define RS_AHEAD 2u
#define RS_HIST_MASK 63u
#define RS_INF UINT32_C(0x3fffffff)
/* Coherence is signed squared normalized payload correlation, per mille.
 * Calibrated against the recording corpus; not additional RF SQL levels. */
#define RS_REFINE_SECOND_MIN 680u
#define RS_REFINE_LATER_MIN 710u
#define RS_WIDEN_MIN 720u
typedef struct {RtRsProjection proj;const int32_t*penalty;} RsMetric;
static int32_t pe(const int32_t*e,unsigned j){return e[j<64?j:127-j];}
static int32_t dot5(const int16_t*a,const int16_t*b){
 int32_t v=0;
#if defined(__ARM_FEATURE_DSP) && defined(__GNUC__)
 for(unsigned i=0;i<4;i+=2){uint32_t x,y;memcpy(&x,a+i,4);memcpy(&y,b+i,4);__asm__ volatile("smlad %0, %1, %2, %0":"+r"(v):"r"(x),"r"(y));}
 return v
#if RT_ML_SPS == 5
 +(int32_t)a[4]*b[4]
#endif
 ;
#else
 for(unsigned i=0;i<RT_ML_SPS;i++)v+=(int32_t)a[i]*b[i];
 return v;
#endif
}
static void rs_project(const int16_t*y,const int16_t*prior,int16_t gain,unsigned alpha,const int32_t*penalty,RsMetric*m){
 int16_t v[RT_ML_SPS];int32_t d[6];
 for(unsigned i=0;i<RT_ML_SPS;i++){
  int32_t p=0;if(alpha&&prior)for(unsigned j=0;j<RT_ML_SPS;j++)p+=(int32_t)prior[j]*ml_a[j][i];
  v[i]=(int16_t)clamp((int32_t)y[i]-(p+(p>=0?2048:-2048))/4096,-32768,32767);
 }
 for(unsigned k=0;k<6;k++){
  int32_t a=dot5(y,ml_h[k]),b=alpha?dot5(v,ml_j[k]):0;
  d[k]=(int32_t)(-2*(int64_t)gain*((int64_t)(256-alpha)*a+(int64_t)alpha*b)/(INT64_C(1)<<27));
 }
 for(unsigned j=0;j<8;j++){
  int32_t hi=0,lo=0;
  for(unsigned k=0;k<3;k++){
   int32_t s=j&(4u>>k)?1:-1;
   hi+=d[k]*(s)+(d[k]<0?-d[k]:d[k]);
   lo+=d[3+k]*(s)+(d[3+k]<0?-d[3+k]:d[3+k]);
  }
  m->proj.hi[j]=hi;m->proj.lo[j]=lo;
 }
 m->penalty=penalty;
}
static __attribute__((noinline)) bool rs_metric(Rx*r,unsigned t,RsMetric*m){
 if(r->in->service)r->in->service(r->in->ctx);
 if(canceled(r->in))return false;
 const int16_t*y=observation(r,t),*prior=t?observation(r,t-1):0;
 rs_project(y,prior,r->gain,r->alpha,r->w->penalty,m);
 return !canceled(r->in);
}
static unsigned rs_direct(const RsMetric*m,unsigned h){
 return (unsigned)(m->proj.hi[h>>3]+m->proj.lo[h&7]+(pe(m->penalty,h*2)+pe(m->penalty,h*2+1)+1)/2);
}
#ifdef RT_RS_TEST
#include <assert.h>
/* Orthogonal to corpus checks: rounding the whitened observation to Q4
 * changes the linear projection by at most half an ADC-Q4 unit per tap.
 * Compare relative pair-marginalized metrics to the original Q16 path. */
void rt_rs_metric_selftest(void){
 uint32_t rng=0x9c022a7du;
 for(unsigned t=0;t<1000;t++){
  int16_t y[RT_ML_SPS],prev[RT_ML_SPS];for(unsigned k=0;k<RT_ML_SPS;k++){
   rng=rng*1664525u+1013904223u;y[k]=(int16_t)((int)(rng%8001u)-4000);
   rng=rng*1664525u+1013904223u;prev[k]=(int16_t)((int)(rng%8001u)-4000);
  }
  int16_t gain=(int16_t)((int)(rng%4097u)-2048);unsigned alpha=t%257u;
  const int16_t*p=t&1?prev:0;int32_t penalty[64];RsMetric m;uint16_t oracle[128];
  rt_ml_metric_penalty(gain,alpha,penalty);rt_ml_metric_cached(y,p,gain,alpha,penalty,oracle);
  rs_project(y,p,gain,alpha,penalty,&m);
  unsigned a[64],b[64],min_a=UINT32_MAX,min_b=UINT32_MAX;bool capped=false;
  for(unsigned h=0;h<64;h++){
   if(oracle[2*h]==65534u||oracle[2*h+1]==65534u)capped=true;
   a[h]=rs_direct(&m,h);b[h]=((unsigned)oracle[2*h]+oracle[2*h+1]+1u)/2u;
   if(a[h]<min_a)min_a=a[h];
   if(b[h]<min_b)min_b=b[h];
  }
  if(capped)continue;
  unsigned bound=12u;
  for(unsigned k=0;k<6;k++){
   unsigned norm=0;for(unsigned j=0;j<RT_ML_SPS;j++)norm+=(unsigned)(ml_j[k][j]<0?-ml_j[k][j]:ml_j[k][j]);
   uint64_t e=(uint64_t)(gain<0?-gain:gain)*alpha*norm;
   bound+=2u*(unsigned)((e+((UINT64_C(1)<<27)-1))/(UINT64_C(1)<<27));
  }
  for(unsigned h=0;h<64;h++){
   int32_t d=(int32_t)(a[h]-min_a)-(int32_t)(b[h]-min_b);
   assert(d<=(int32_t)bound&&d>=-(int32_t)bound);
  }
 }
}
#endif
/* Delay one fewer symbol than the complete trellis: future-most weak tap
 * is averaged; older taps belong to each surviving path. */
static __attribute__((noinline)) bool rs_hard(Rx*r,unsigned n,unsigned len){
 uint32_t a[RS_STATES],b[RS_STATES];
 uint8_t hist[RS_STATES]={0},next[RS_STATES],run[RS_STATES]={0},nr[RS_STATES],stuff[RS_STATES]={0},ns[RS_STATES];
 unsigned initial=0;for(int i=(int)RS_AHEAD-6;i<(int)RS_AHEAD;i++)initial=(initial<<1)|(ml_known[i<0?0:i]>0);
 for(unsigned s=0;s<RS_STATES;s++)a[s]=RS_INF;
 a[initial&RS_MASK]=0;hist[initial&RS_MASK]=initial;
 for(unsigned t=0;t<n;t++){
  unsigned i=t+RS_AHEAD;RsMetric m;
  if(!rs_metric(r,t,&m))return false;
  for(unsigned s=0;s<RS_STATES;s++)b[s]=RS_INF;
  uint8_t path=0;unsigned best=RS_INF;
  for(unsigned p=0;p<RS_STATES;p++){
   if(a[p]==RS_INF)continue;
   for(unsigned bit=0;bit<2;bit++){
    if(i<40&&bit!=(unsigned)(ml_known[i]>0))continue;
    unsigned hd=bit==(hist[p]&1u),g=run[p],st=stuff[p];
    if(i==40){g=0;st=0;}
    if(len&&i>=40&&g!=14){
     if(g<6){
      int remain=(int)len-(int)(i-40)+(int)st;
      if(g==5){if(hd)continue;g=0;st++;}
      else if(!remain){if(hd)continue;g=7;}
      else{if(remain<0)continue;g=hd?g+1:0;}
     }else{if(hd!=(g<13))continue;g++;}
    }
    unsigned h=((hist[p]<<1)|bit)&RS_HIST_MASK,s=h&RS_MASK;
    unsigned v=a[p]+rs_direct(&m,h);
    if(v<b[s]){
     b[s]=v;next[s]=(uint8_t)h;nr[s]=(uint8_t)g;ns[s]=(uint8_t)st;
     unsigned mask=1u<<s;path=(uint8_t)((path&~mask)|((p>>(RS_BITS-1u))<<s));
     if(v<best)best=v;
    }
   }
  }
  if(best==RS_INF)return false;
  for(unsigned s=0;s<RS_STATES;s++){a[s]=b[s]==RS_INF?RS_INF:b[s]-best;if(b[s]!=RS_INF){hist[s]=next[s];run[s]=nr[s];stuff[s]=ns[s];}}
  r->w->trellis.rs_path[t]=path;
 }
 unsigned s=0;for(unsigned i=1;i<RS_STATES;i++)if(a[i]<a[s])s=i;
 for(unsigned t=n;t-->0;){unsigned i=t+RS_AHEAD;if(i<n)r->w->level[i]=(s&1u)?1:-1;s=(s>>1)|(((r->w->trellis.rs_path[t]>>s)&1u)<<(RS_BITS-1u));}
 for(unsigned i=0;i<RS_AHEAD;i++)r->w->level[i]=ml_known[i];
 return true;
}

#define RS_UNREACH 65535u
static void rs_init(RtRsRow*a){
 unsigned h=0;for(int i=(int)RS_AHEAD-6;i<(int)RS_AHEAD;i++)h=(h<<1)|(ml_known[i<0?0:i]>0);
 for(unsigned s=0;s<RS_STATES;s++){a->cost[s]=RS_UNREACH;a->hist[s]=0;}
 a->cost[h&RS_MASK]=0;a->hist[h&RS_MASK]=(uint8_t)h;
}
static bool rs_allowed(unsigned t,unsigned b){return t+RS_AHEAD>=40||b==(unsigned)(ml_known[t+RS_AHEAD]>0);}
static __attribute__((noinline)) bool rs_forward(Rx*r,unsigned t,const RtRsRow*a,RtRsRow*b,RtRsProjection*projection){
 RsMetric m;if(!rs_metric(r,t,&m))return false;
 if(projection)*projection=m.proj;
 unsigned raw[RS_STATES],best=RS_INF;
 for(unsigned s=0;s<RS_STATES;s++)raw[s]=RS_INF;
 for(unsigned p=0;p<RS_STATES;p++)if(a->cost[p]!=RS_UNREACH){
  for(unsigned bit=0;bit<2;bit++)if(rs_allowed(t,bit)){
   unsigned h=((a->hist[p]<<1)|bit)&RS_HIST_MASK,s=h&RS_MASK,v=a->cost[p]+rs_direct(&m,h);
   if(v<raw[s]){raw[s]=v;b->hist[s]=(uint8_t)h;if(v<best)best=v;}
  }
 }
 for(unsigned s=0;s<RS_STATES;s++){b->cost[s]=raw[s]==RS_INF?RS_UNREACH:(uint16_t)clamp((int32_t)(raw[s]-best),0,65534);if(raw[s]==RS_INF)b->hist[s]=0;}
 return true;
}
static __attribute__((noinline)) bool rs_backward(Rx*r,unsigned t,const RtRsRow*a,uint16_t back[RS_STATES],const RtRsProjection*projection){
 /* The protected ADC window and model are immutable throughout rs_soft.
    Reuse the exact projections of the same symbol from local forward
    recomputation; neither the posterior nor the rounding changes. */
#ifdef RT_RS_UNCACHED /* Host-only regression oracle. */
 (void)projection;RsMetric m;if(!rs_metric(r,t,&m))return false;
#else
 if(r->in->service)r->in->service(r->in->ctx);
 if(canceled(r->in))return false;
 RsMetric m={.proj=*projection,.penalty=r->w->penalty};
#endif
 unsigned value[RS_STATES*2],best=RS_INF,minback=RS_INF,raw[RS_STATES];
 uint8_t hist[RS_STATES*2];uint32_t den=0,second[RT_ML_SPS]={0};int32_t mean[RT_ML_SPS]={0};
 for(unsigned p=0;p<RS_STATES;p++){
  raw[p]=RS_INF;
  for(unsigned bit=0;bit<2;bit++){
   unsigned j=p*2+bit,h=((a->hist[p]<<1)|bit)&RS_HIST_MASK,s=h&RS_MASK;
   hist[j]=(uint8_t)h;value[j]=RS_INF;
   if(!rs_allowed(t,bit)||back[s]==RS_UNREACH||a->cost[p]==RS_UNREACH)continue;
   unsigned v=rs_direct(&m,h)+back[s];if(v<raw[p])raw[p]=v;
   v+=a->cost[p];value[j]=v;if(v<best)best=v;
  }
  if(raw[p]<minback)minback=raw[p];
 }
 for(unsigned j=0;j<RS_STATES*2;j++){
  if(value[j]==RS_INF)continue;
  unsigned delta=(value[j]-best+1u)/2u;if(delta>=1537)continue;
  unsigned q=ml_exp[delta],h=hist[j]*2u;den+=q;
  for(unsigned k=0;k<RT_ML_SPS;k++){mean[k]+=(int32_t)q*((ml_t[h][k]+ml_t[h+1][k])/2);second[k]+=q*((ml_t2[h][k]+ml_t2[h+1][k])/2);}
 }
 int16_t mu[RT_ML_SPS]={0};uint16_t sec[RT_ML_SPS]={0};
 if(den)for(unsigned k=0;k<RT_ML_SPS;k++){mu[k]=(int16_t)(mean[k]/(int32_t)den);sec[k]=(uint16_t)(second[k]/den);}
 expect(r,t,mu,sec);
 for(unsigned p=0;p<RS_STATES;p++)back[p]=raw[p]==RS_INF?RS_UNREACH:(uint16_t)clamp((int32_t)(raw[p]-minback),0,65534);
 return true;
}
static __attribute__((noinline)) bool rs_soft(Rx*r,unsigned n){
 RtRsScratch*s=&r->w->trellis.soft.rs;
 RtRsRow *cp=s->cp,*rows=s->rows,a,b;
 rs_init(&a);cp[0]=a;
 for(unsigned t=0;t<n;t++){
  if(!rs_forward(r,t,&a,&b,0))return false;
  a=b;
  if((t+1)%RT_RS_BLOCK==0)cp[(t+1)/RT_RS_BLOCK]=a;
 }
 uint16_t back[RS_STATES]={0};
 for(unsigned hi=n;hi;){
  unsigned lo=((hi-1)/RT_RS_BLOCK)*RT_RS_BLOCK;rows[0]=cp[lo/RT_RS_BLOCK];
  for(unsigned t=lo;t<hi;t++)if(!rs_forward(r,t,&rows[t-lo],&rows[t-lo+1],&s->projection[t-lo]))return false;
  for(unsigned t=hi;t-->lo;)if(!rs_backward(r,t,&rows[t-lo],back,&s->projection[t-lo]))return false;
  hi=lo;
 }
 return true;
}
/* Keep large timing-fit locals out of the trellis call chain. */
static __attribute__((noinline)) bool refit(Rx*r,int32_t start,int sign,unsigned it,unsigned ln,bool fast){
 RtMlPacketWork*w=r->w;unsigned n=r->n;
  unsigned full=ln?40+ln:210;if(full<130)full=130;if(full>n-8)full=n-8;
  unsigned end=!it&&full>210?210:full;unsigned groups=(end-8)/90;if(groups<2)groups=2;if(groups>MAXG)groups=MAXG;
  Fit f={r,end,groups,{0}};
  for(unsigned t=8;t<end;t++){int z=0;for(unsigned k=0;k<RT_ML_SPS;k++)z+=mean_q4(r,t,k);w->trellis.soft.fit.zs[t-8]=(int16_t)(z/RT_ML_SPS);}
  smooth(w->trellis.soft.fit.zs,end-8);
  Moment m[MAXG];moments(&f,r->start,r->period,m);float old=r->gain/1024.f;weights(&f,m,old);
  /* Search timing at the frame midpoint, then vary clock slope while
   * keeping the midpoint fixed. This decorrelates phase and symbol rate. */
  for(unsigned j=0;j<(fast?1u:2u);j++){
   r->start=start+(fast?fast_search:search)(&f,start,r->period,-PHASE_MAX,PHASE_MAX,true,old);if(canceled(r->in))return false;
   int32_t middle=(int32_t)(end+8u)/2,center=r->start+middle*r->period;
   int32_t lo=clamp((center-start-PHASE_MAX)/middle-PERIOD,-PERIOD_MAX,PERIOD_MAX),hi=clamp((center-start+PHASE_MAX)/middle-PERIOD,-PERIOD_MAX,PERIOD_MAX);
   r->period=PERIOD+(fast?fast_search:search)(&f,PERIOD,center,lo,hi,false,old);if(canceled(r->in))return false;
   r->start=center-middle*r->period;
  }
  moments(&f,r->start,r->period,m);float g=fit_gain(&f,m,sign,it);r->gain=(int16_t)(g*1024);
  for(unsigned t=0;t<n;t++){int32_t d=0,z=0;int16_t row[RT_ML_SPS];raw_row(r,t,r->start,r->period,row);for(unsigned k=0;k<RT_ML_SPS;k++){d+=row[k];z+=mean_q4(r,t,k);}w->dc[t]=(int16_t)clamp((d-z*r->gain/1024)/RT_ML_SPS,-32768,32767);}
  smooth(w->dc,n);
  /* Match the four-block heteroscedastic residual and gain-ratio rule
   * of the frozen host algorithm, across the complete available frame. */
  f.end=full;f.groups=4;
  for(unsigned t=8;t<full;t++){int z=0;for(unsigned k=0;k<RT_ML_SPS;k++)z+=mean_q4(r,t,k);w->trellis.soft.fit.zs[t-8]=(int16_t)(z/RT_ML_SPS);}
  smooth(w->trellis.soft.fit.zs,full-8);moments(&f,r->start,r->period,m);
  float minq=1e9f,maxq=0,localmin=1e9f,localmax=0,head=0,tail=0;
  for(unsigned j=0;j<4;j++){
   float q=quality(&m[j],g);if(q<minq)minq=q;if(q>maxq)maxq=q;if(j<2)head+=q;else tail+=q;
   float local=(float)m[j].yz/(float)(m[j].zz?m[j].zz:1);if(local<0)local=-local;
   if(local<localmin)localmin=local;
   if(local>localmax)localmax=local;
  }
  float ratio=maxq/(minq>1?minq:1),tr=tail/(head>2?head:2),gr=localmin/(localmax>.1f?localmax:.1f);
  r->alpha=(unsigned)(256.f*(.15f+.2f*it)*(gr<.82f?clip((2.5f-ratio)/1.5f,0,1):clip(2.5f-tr,0,1)));
 return true;
}
bool rt_ml_packet_reference(RtMlPacketWork*w,const RtMlInput*in,int32_t start,int polarity,RtMlPacket*out){
 if(!w||!in||!out||!in->sample||in->count<700||in->count>32000||start< -40*Q||start>=(int32_t)in->count*Q)return false;
 unsigned n=(unsigned)(((int64_t)in->count*Q-start)/PERIOD);if(n>RT_ML_MAX)n=RT_ML_MAX;if(n<140)return false;
 memset(out,0,sizeof *out);Rx r={.w=w,.in=in,.n=n,.start=start,.period=PERIOD};int sign=polarity<0?-1:1;
 init(&r,sign);model_changed(&r);if(canceled(in))return false;if(!rt_ml_hard(&w->trellis,n,metric,&r,ml_known,w->level))return false;
 unsigned capacity=n,ln=len_for(header(w->level,n));out->start_q16=start;out->period_q16=PERIOD;out->gain_q10=r.gain;
 if(frame(w->level,n,out))return true;
 for(unsigned it=0;it<5;it++){
  if(canceled(in))return false;
  /* When the header is plausible, keep enough for the largest stuffing
   * overhead, flag and margin. Never restrict an unknown type. */
  unsigned max=ln?40u+ln+(ln+4u)/5u+16u:capacity;
  n=capacity<max?capacity:max;r.n=n;
  if(!rt_ml_soft(&w->trellis,n,metric,&r,ml_known,expect,&r))return false;
  if(!refit(&r,start,sign,it,ln,false))return false;
  model_changed(&r);
  bool ok=ln&&n>40+ln+8?rt_ml_hdlc(&w->trellis,n,metric,&r,ml_known,ln,w->level):rt_ml_hard(&w->trellis,n,metric,&r,ml_known,w->level);
  if(!ok)return false;
  ln=len_for(header(w->level,n));out->iterations=(uint8_t)(it+1);out->gain_q10=r.gain;out->start_q16=r.start;out->period_q16=r.period;
  if(frame(w->level,n,out))return true;
 }
 return false;
}
static unsigned rs_quality(Rx*r,unsigned ln){
 unsigned end=ln?40+ln:r->n<240?r->n:240;
 if(end>r->n-4)end=r->n-4;
 int64_t yy=0,yz=0,zz=0;
 for(unsigned t=40;t<end;t++){
  unsigned pat=0;for(int k=-3;k<=3;k++){unsigned i=(unsigned)clamp((int)t+k,0,(int)r->n-1);pat=(pat<<1)|(r->w->level[i]>0);}
  int16_t row[RT_ML_SPS];raw_row(r,t,r->start,r->period,row);
  for(unsigned k=0;k<RT_ML_SPS;k++){int32_t y=row[k]-r->w->dc[t],z=(int32_t)ml_t[pat][k]*r->gain/16384;yy+=(int64_t)y*y;yz+=(int64_t)y*z;zz+=(int64_t)z*z;}
 }
 if(!yy||!zz||yz<=0)return 0;
 float q=(float)yz*(float)yz/((float)yy*(float)zz);
 return (unsigned)(q*1000.f);
}
static bool rs_packet(RtMlPacketWork*w,const RtMlInput*in,int32_t start,int polarity,unsigned max_iters,bool quick,bool economical,RtMlPacket*out){
 if(!w||!in||!out||!in->sample||in->count<700||in->count>32000||start< -40*Q||start>=(int32_t)in->count*Q)return false;
 unsigned n=(unsigned)(((int64_t)in->count*Q-start)/PERIOD);if(n>RT_ML_MAX)n=RT_ML_MAX;if(n<140)return false;
 memset(out,0,sizeof *out);Rx r={.w=w,.in=in,.n=n,.start=start,.period=PERIOD};int sign=polarity<0?-1:1;
 init(&r,sign);model_changed(&r);if(canceled(in))return false;if(!rs_hard(&r,n,0))return false;
 unsigned capacity=n,ln=len_for(header(w->level,n));out->start_q16=start;out->period_q16=PERIOD;out->gain_q10=r.gain;
 if(frame(w->level,n,out))return true;
 if(quick&&ln&&n<40u+ln+8u)return false;
 unsigned quality=0;
 for(unsigned it=0;it<max_iters;it++){
  /* Cooperatively service RF/DMA/PTT at every expensive iteration boundary. */
  if(in->service)in->service(in->ctx);
  if(canceled(in))return false;
  /* When the header is plausible, keep enough for the largest stuffing
   * overhead, flag and margin. Never restrict an unknown type. */
  unsigned max=ln?40u+ln+(ln+4u)/5u+16u:capacity;
  n=capacity<max?capacity:max;r.n=n;
  
  if(!rs_soft(&r,n))return false;

  if(!refit(&r,start,sign,it,ln,true))return false;
  model_changed(&r);
  
  bool ok=rs_hard(&r,n,ln&&n>40+ln+8?ln:0);

  if(!ok)return false;
  ln=len_for(header(w->level,n));out->iterations=(uint8_t)(it+1);out->gain_q10=r.gain;out->start_q16=r.start;out->period_q16=r.period;

  if(frame(w->level,n,out))return true;
  if(quick&&it+1u==max_iters)return false;
  quality=rs_quality(&r,ln);
  if(canceled(in))return false;
  /* Model coherence, not RSSI or absolute ADC amplitude. All candidates
     reach the same reduced-state trellis. Stop expensive refinement
     when residuals are inconsistent; preserve weak coherent candidates. */
  /* Independent conservative budget for shared RF. CRC was checked first.
     Do not discard the exact widening path for coherent candidates. */
  if(economical&&quality<(it==0?620u:it==1?720u:760u))return false;
  if(it>=1&&quality<RS_REFINE_SECOND_MIN)break;
  if(it>=2&&quality<RS_REFINE_LATER_MIN)break;
 }
 /* Increase precision only for a coherent, well-formed frame with bad FCS.
    Same seven-symbol model, no payload knowledge or CRC-guided bit trials. */
 if(!quick&&out->fcs_bad&&quality>=RS_WIDEN_MIN){
  if(in->service)in->service(in->ctx);
  if(canceled(in))return false;
  RtMlPacket exact;
  if(rt_ml_packet_reference(w,in,start,polarity,&exact)){*out=exact;return true;}
 }
 return false;
}
bool rt_ml_packet(RtMlPacketWork*w,const RtMlInput*in,int32_t start,int polarity,RtMlPacket*out){
 return rs_packet(w,in,start,polarity,5,false,false,out);
}
bool rt_ml_packet_quick(RtMlPacketWork*w,const RtMlInput*in,int32_t start,int polarity,unsigned rounds,RtMlPacket*out){
 return rs_packet(w,in,start,polarity,rounds>2u?2u:rounds,true,false,out);
}

bool rt_ml_packet_budget(RtMlPacketWork*w,const RtMlInput*in,int32_t start,int polarity,bool economical,RtMlPacket*out){
 return rs_packet(w,in,start,polarity,5,false,economical,out);
}
