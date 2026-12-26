#include "ais_payload_stream.h"
#include "ais_mlse_model.h"
#include <string.h>
#define PS_PERIOD 263219u
#define PS_PERIOD_MIN 261000u
#define PS_PERIOD_MAX 265000u
#define PS_INF UINT32_C(0x3fffffff)
#define PS_EARLY 2u
#define PS_INITIAL_T 38u
#ifndef PS_STRUCT
#define PS_STRUCT 1
#endif
#ifndef PS_ITER
#define PS_ITER 2
#endif
#ifndef PS_ALPHA
#define PS_ALPHA 96u
#endif
#ifndef PS_INIT_MODE
#define PS_INIT_MODE 3
#endif
#ifndef PS_FIT_RAD
#define PS_FIT_RAD 8u
#endif
#ifndef PS_PHASE
#define PS_PHASE 1
#endif
typedef struct {uint32_t pos;uint16_t frac;} Position;
typedef struct {int16_t y[RT_PS_WINDOW][4],dc[RT_PS_WINDOW];uint64_t path;unsigned n;} Window;
static int32_t clip(int32_t v,int32_t lo,int32_t hi){return v<lo?lo:v>hi?hi:v;}
static bool before(uint32_t a,uint32_t b){return (int32_t)(a-b)<0;}
static bool service(const RtMlInput*in){if(in->service)in->service(in->ctx);return !(in->cancel&&in->cancel(in->ctx));}
static void step_pos(Position*p,int32_t q){
 int32_t sum=(int32_t)p->frac+q,whole=sum/65536,frac=sum%65536;
 if(frac<0){whole--;frac+=65536;}
 p->pos+=(uint32_t)whole;p->frac=(uint16_t)frac;
}
bool rt_ps_start(RtPayloadStream*r,uint32_t base,const RtMlCandidate*c,bool adaptive){
 memset(r,0,sizeof *r);
 if(!c||(c->polarity!=1&&c->polarity!=-1))return false;
 int32_t whole=c->start_q16/65536,frac=c->start_q16%65536;
 if(frac<0){whole--;frac+=65536;}
 r->start_sample=base+(uint32_t)whole;r->start_frac=(uint16_t)frac;
 Position p={r->start_sample,r->start_frac};
 r->period_q16=PS_PERIOD;r->t=PS_INITIAL_T;r->decoded=40;
 step_pos(&p,(int32_t)(r->t*r->period_q16));
 r->sample_pos=p.pos;r->sample_frac=p.frac;r->epoch_base=base;
 r->polarity=c->polarity;r->correlation=c->correlation;r->dc_q4=r->initial_dc_q4=c->dc_q4;
 r->gain_q10=r->initial_gain_q10=(uint32_t)clip((int32_t)c->gain_q10,32,1048576);
 r->crc=0xffff;r->prev=ml_known[39]>0;r->adaptive=adaptive;
 unsigned h=0;for(unsigned i=34;i<40;i++)h=(h<<1)|(ml_known[i]>0);
 r->hist=(uint8_t)h;r->status=RT_PS_ACTIVE;return true;
}
uint32_t rt_ps_retain_from(const RtPayloadStream*r){return r->sample_pos-r->epoch_base>=2u?r->sample_pos-2u:r->epoch_base;}
static bool row(Position p,uint32_t period,const RtMlInput*in,uint32_t base,int16_t y[4]){
 if(before(p.pos,base))return false;
 unsigned last=UINT32_MAX;int32_t a=0,b=0;
 for(unsigned k=0;k<4;k++){
  uint32_t q=p.frac+(2*k+1)*period/8u;
  unsigned pos=p.pos-base+(q>>16);
  if(pos>=in->count||in->count-pos<2)return false;
  if(pos!=last){a=last!=UINT32_MAX&&pos==last+1?b:in->sample(in->ctx,pos);b=in->sample(in->ctx,pos+1);last=pos;}
  y[k]=(int16_t)((a-2048)*16+(b-a)*(int32_t)(q&65535u)/4096);
 }
 return true;
}
static bool available(Position p,uint32_t period,const RtMlInput*in,uint32_t base,unsigned n){
 if(!n||before(p.pos,base))return false;
 step_pos(&p,(int32_t)((n-1u)*period));
 uint32_t tail=p.pos-base+((p.frac+7u*period/8u)>>16);
 return tail<in->count&&in->count-tail>=2u;
}
static unsigned collect(Window*w,Position p,uint32_t period,const RtMlInput*in,uint32_t base,unsigned max){
 unsigned n=0;
 for(;n<max;n++){if(!row(p,period,in,base,w->y[n]))break;step_pos(&p,(int32_t)period);}
 return n;
}
static int32_t dot4(const int16_t*a,const int16_t*b){
 int32_t d=0;
#if defined(__ARM_FEATURE_DSP) && defined(__GNUC__)
 for(unsigned k=0;k<4;k+=2){uint32_t v,w;memcpy(&v,a+k,4);memcpy(&w,b+k,4);__asm__ volatile("smlad %0, %1, %2, %0":"+r"(d):"r"(v),"r"(w));}
#else
 for(unsigned k=0;k<4;k++)d+=(int32_t)a[k]*b[k];
#endif
 return d;
}
static void norm_row(const int16_t raw[4],int dc,uint32_t inv,int pol,int16_t y[4]){
 for(unsigned k=0;k<4;k++){
  int64_t v=(int64_t)(raw[k]-dc)*inv*pol;
  y[k]=(int16_t)clip((int32_t)(v/16384),-8192,8192);
 }
}
static void projection(const int16_t y[4],const int16_t*prior,unsigned alpha,int32_t hi[8],int32_t lo[8]){
 int32_t d[6];int16_t v[4];
 for(unsigned k=0;k<4;k++){
  int32_t p=0;if(alpha&&prior)for(unsigned j=0;j<4;j++)p+=(int32_t)prior[j]*ml_a[j][k];
  v[k]=(int16_t)clip(y[k]-p/4096,-32768,32767);
 }
 for(unsigned k=0;k<6;k++){
  int32_t a=dot4(y,ml_h[k]);
  if(alpha)a=(int32_t)(((int64_t)(256-alpha)*a+(int64_t)alpha*dot4(v,ml_j[k]))/256);
  d[k]=-a/256;
 }
 for(unsigned j=0;j<8;j++){
  int32_t a=0,b=0;
  for(unsigned k=0;k<3;k++){
   int32_t s=j&(4u>>k)?1:-1;
   a+=d[k]*s+(d[k]<0?-d[k]:d[k]);b+=d[k+3]*s+(d[k+3]<0?-d[k+3]:d[k+3]);
  }
  hi[j]=a;lo[j]=b;
 }
}
static unsigned length_for(unsigned type){
 switch(type){case 1:case 2:case 3:case 18:return 184;case 5:return 440;case 10:return 88;case 19:return 328;case 27:return 112;default:return 0;}
}
static bool wire_bit(RtPsWire*w,unsigned bit){
 if(w->free)return true;
 if(w->ones==5&&w->flagpos==0){
  if(bit){if(w->length)return false;w->free=true;return true;}
  w->ones=0;return true;
 }
 if(w->length&&w->bits==w->length){
  if(bit!=((0x7eu>>w->flagpos)&1u))return false;
  if(++w->flagpos==8)w->free=true;
  return true;
 }
 if(w->bits<8){
  w->head|=(uint8_t)(bit<<w->bits);
  if(w->bits==7)w->length=(uint16_t)length_for(w->head>>2);
 }
 w->bits++;w->ones=bit?w->ones+1u:0;return true;
}
/* One bounded trellis over the local block; the 64-bit survivor register
 * holds its N<=48 decisions plus the six levels preceding this window. */
static bool trellis(RtPayloadStream*r,Window*w,uint32_t gain,unsigned alpha,bool structured,const RtMlInput*in){
 uint32_t costs[8];uint64_t paths[8]={0};RtPsWire wire[8]={0};
 for(unsigned s=0;s<8;s++)costs[s]=PS_INF;
 paths[r->hist&7]=r->hist;costs[r->hist&7]=0;wire[r->hist&7]=r->wire;
 uint32_t inv=(UINT32_C(1)<<24)/gain;
 int16_t prior[4]={0};unsigned best=0;
 for(unsigned t=0;t<w->n;t++){
  if((t&15u)==0&&!service(in))return false;
  int32_t hi[8],lo[8];int16_t y[4];norm_row(w->y[t],w->dc[t],inv,r->polarity,y);
  unsigned a=t?alpha:0;projection(y,prior,a,hi,lo);memcpy(prior,y,8);
  uint32_t nc[8];uint64_t np[8]={0};RtPsWire nw[8]={0};for(unsigned s=0;s<8;s++)nc[s]=PS_INF;
  for(unsigned p=0;p<8;p++)if(costs[p]!=PS_INF){
   for(unsigned b=0;b<2;b++){
    uint64_t path=(paths[p]<<1)|b;unsigned h=(unsigned)path&63u,s=h&7;
    RtPsWire ws=wire[p];unsigned penalty=0;
    if(structured&&!wire_bit(&ws,b==(paths[p]&1u))){
#if PS_STRUCT == 1
     continue;
#else
     penalty=PS_STRUCT;ws.free=true;
#endif
    }
    unsigned e=(ml_e[2*h]+ml_e[2*h+1]+32u)/64u;
    if(a)e=(e*(256-a)+((ml_f[2*h]+ml_f[2*h+1]+32u)/64u)*a+128u)/256u;
    uint32_t v=costs[p]+(uint32_t)(hi[h>>3]+lo[h&7])+e+penalty;
    if(v<nc[s]){nc[s]=v;np[s]=path;nw[s]=ws;}
   }
  }
  best=0;for(unsigned s=1;s<8;s++)if(nc[s]<nc[best])best=s;
  if(nc[best]==PS_INF)return false;
  for(unsigned s=0;s<8;s++){paths[s]=np[s];wire[s]=nw[s];costs[s]=nc[s]==PS_INF?PS_INF:nc[s]-nc[best];}
 }
 w->path=paths[best];r->trellis_steps+=(uint16_t)w->n;return true;
}
/* Extract waveform model for symbol j. The last row's weakest future
 * symbol is unknown; use the pair mean there instead of inventing it. */
static int32_t model(const Window*w,unsigned j,unsigned k){
 unsigned lag=w->n-1u-j;
 if(!lag){unsigned h=(unsigned)w->path&63u;return (ml_t[2*h][k]+ml_t[2*h+1][k])/2;}
 unsigned h=(unsigned)(w->path>>(lag-1u))&127u;return ml_t[h][k];
}
static int16_t initial_dc(const Window*w,int16_t initial){
#if PS_INIT_MODE == 0
 (void)w;return initial;
#else
 int16_t a[RT_PS_WINDOW];unsigned n=0;int32_t lo=INT32_MAX,hi=INT32_MIN;(void)initial;
 for(unsigned j=0;j<w->n;j++){
  int32_t d=0;for(unsigned k=0;k<4;k++){int16_t v=w->y[j][k];d+=v;if(v<lo)lo=v;if(v>hi)hi=v;}
  int16_t v=(int16_t)(d/4);unsigned i=n++;while(i&&a[i-1]>v){a[i]=a[i-1];i--;}a[i]=v;
 }
#if PS_INIT_MODE == 1
 return (int16_t)((a[n/8]+a[n-1-n/8])/2);
#elif PS_INIT_MODE == 2
 return (int16_t)((lo+hi)/2);
#else
 return a[n/2];
#endif
#endif
}
/* Local gain/phase estimate using provisional survivor decisions. No CRC or
 * known payload used. The scalar DC fit on the residual is centered across
 * the short block, rather than delayed by the whole packet. */
static bool fit(RtPayloadStream*r,Window*w,uint32_t*gain,int32_t*phase){
 int64_t sx=0,sy=0,xx=0,xy=0,yy=0,sd=0,dd=0,dy=0,dx=0;
 for(unsigned j=0;j<w->n;j++)for(unsigned k=0;k<4;k++){
  int32_t x=model(w,j,k)/8,y=w->y[j][k]/4;
  int32_t a=k?model(w,j,k-1):model(w,j?j-1:j,3),b=k<3?model(w,j,k+1):model(w,j+1<w->n?j+1:j,0);
  int32_t d=(b-a)/16;
  sx+=x;sy+=y;xx+=x*x;xy+=x*y;yy+=y*y;sd+=d;dd+=d*d;dy+=d*y;dx+=d*x;
 }
 int64_t n=4u*w->n;
 xx=xx-sx*sx/n;xy=xy-sx*sy/n;yy=yy-sy*sy/n;
 dd=dd-sd*sd/n;dy=dy-sd*sy/n;dx=dx-sd*sx/n;
 if(xx<=0||yy<=0||xy*r->polarity<=0||xy*xy<xx*yy/2)return false;
 int32_t g=clip((int32_t)(xy*8192/xx)*r->polarity,(int32_t)r->initial_gain_q10/2,(int32_t)r->initial_gain_q10*2);
 *gain=(uint32_t)((g+(int32_t)r->gain_q10)/2);
 *phase=0;
#if PS_PHASE
 int64_t vd=dd-dx*dx/xx,rd=dy-xy*dx/xx;
 if(vd>dd/4&&vd>1024&&g>0){
  int64_t q=-rd*536870912LL/(vd*g*r->polarity);
  *phase=(int32_t)(q<-32768?-32768:q>32768?32768:q);
 }
#endif
 return true;
}
static void dc_fit(RtPayloadStream*r,Window*w,uint32_t gain){
 int32_t residual[RT_PS_WINDOW],sum=0;unsigned n=w->n;
 for(unsigned j=0;j<n;j++){
  int32_t sy=0,sx=0;for(unsigned k=0;k<4;k++){sy+=w->y[j][k];sx+=model(w,j,k);}
  residual[j]=(int32_t)(sy/4-(int64_t)sx*gain*r->polarity/65536);
 }
 unsigned hi=PS_FIT_RAD+1u;if(hi>n)hi=n;
 for(unsigned j=0;j<hi;j++)sum+=residual[j];
 unsigned lo=0;
 for(unsigned j=0;j<n;j++){
  int32_t dc=sum/(int32_t)(hi-lo);
  w->dc[j]=(int16_t)clip(dc,-32768,32767);
  if(j>=PS_FIT_RAD)sum-=residual[lo++];
  if(hi<n)sum+=residual[hi++];
 }
}
static void crc_byte(RtPayloadStream*r,uint8_t v){
 r->crc^=v;for(unsigned j=0;j<8;j++)r->crc=(uint16_t)((r->crc>>1)^((r->crc&1)?0x8408u:0));
}
static void decided(RtPayloadStream*r,unsigned level){
 unsigned bit=level==r->prev;r->prev=(uint8_t)level;
 if(r->pending==8){
  unsigned b=r->shift>>7;
  if(r->ones==5){if(b){r->status=RT_PS_BAD_FORMAT;return;}r->ones=0;}
  else {
   if(r->bits>=8u*RT_PS_MAX_BYTES){r->status=RT_PS_TIMEOUT;return;}
   if(!(r->bits&7u))r->raw[r->bits>>3]=0;
   r->raw[r->bits>>3]|=(uint8_t)(b<<(r->bits&7u));r->bits++;
   r->ones=b?r->ones+1u:0;
   if(!(r->bits&7u))crc_byte(r,r->raw[(r->bits>>3)-1]);
  }
 }else r->pending++;
 r->shift=(uint8_t)((r->shift<<1)|bit);
 if(r->pending==8&&r->shift==0x7e){
  if(r->bits<56u||(r->bits&7u)||r->ones==5)r->status=RT_PS_BAD_FORMAT;
  else if(r->crc!=0xf0b8u)r->status=RT_PS_BAD_FCS;
  else {r->bytes=(uint8_t)(r->bits>>3);r->status=RT_PS_VALID;}
 }
}
static RtPsStatus process(RtPayloadStream*r,const RtMlInput*in,uint32_t base,bool final){
 Window w;Position p={r->sample_pos,r->sample_frac};
 unsigned max=RT_PS_MAX_SYMBOLS-r->t;if(max>RT_PS_WINDOW)max=RT_PS_WINDOW;
 if(!final&&!available(p,r->period_q16,in,base,max))return RT_PS_ACTIVE;
 w.n=collect(&w,p,r->period_q16,in,base,max);
 if(!w.n)return final?RT_PS_TRUNCATED:RT_PS_ACTIVE;
 if(!final&&w.n<max)return RT_PS_ACTIVE;
 r->observations+=(uint16_t)w.n;
 int16_t dc=r->t==PS_INITIAL_T?initial_dc(&w,r->dc_q4):r->dc_q4;
 for(unsigned j=0;j<w.n;j++)w.dc[j]=dc;
 if(!trellis(r,&w,r->gain_q10,PS_ALPHA,false,in))return RT_PS_CANCELED;
 uint32_t gain=r->gain_q10;int32_t phase=0;
 for(unsigned it=0;it<PS_ITER&&r->adaptive&&w.n>=12&&fit(r,&w,&gain,&phase);it++){
  /* Fit only this window. Reinterpolation never consumes samples outside
   * the immutable view; if the phase adjustment would cross its boundary,
   * keep the original position and still refine DC/gain. */
  Position q=p;step_pos(&q,phase);
  int32_t period=(int32_t)r->period_q16;
  if(r->t!=PS_INITIAL_T)period=clip(period+phase/(int32_t)(RT_PS_ADVANCE*8u),PS_PERIOD_MIN,PS_PERIOD_MAX);
  if(available(q,(uint32_t)period,in,base,w.n)){
   if(collect(&w,q,(uint32_t)period,in,base,w.n)!=w.n)return RT_PS_GAP;
   p=q;r->period_q16=(uint32_t)period;r->phase_updates++;
  }
  dc_fit(r,&w,gain);
  if(!trellis(r,&w,gain,PS_ALPHA,PS_STRUCT!=0,in)){
   if(!service(in)||!trellis(r,&w,gain,PS_ALPHA,false,in))return RT_PS_CANCELED;
  }
  r->gain_q10=gain;r->updates++;
 }
 unsigned commit=w.n==RT_PS_WINDOW?RT_PS_ADVANCE:w.n;
 if(final&&w.n<RT_PS_WINDOW)commit=w.n;
 if(commit>RT_PS_ADVANCE&&!final&&r->t+commit<RT_PS_MAX_SYMBOLS)commit=RT_PS_ADVANCE;
 unsigned j=0;
 for(;j<commit&&r->status==RT_PS_ACTIVE;j++){
  unsigned b=(unsigned)(w.path>>(w.n-1u-j))&1u;
  if(!wire_bit(&r->wire,b==r->prev))r->wire.free=true;
  decided(r,b);r->decoded++;
  r->hist=(uint8_t)(((r->hist<<1)|b)&63u);
 }
 /* Only committed symbols advance the shared stream; the lookahead is
  * deliberately revisited once as the next bounded block's prefix. */
 r->dc_q4=w.dc[j?j-1:0];r->t+=(uint16_t)j;r->windows++;
 step_pos(&p,(int32_t)(j*r->period_q16));r->sample_pos=p.pos;r->sample_frac=p.frac;
 return (RtPsStatus)r->status;
}
RtPsStatus rt_ps_push(RtPayloadStream*r,const RtMlInput*in,uint32_t base,bool final){
 if(r->status!=RT_PS_ACTIVE)return (RtPsStatus)r->status;
 if(!in||!in->sample||before(rt_ps_retain_from(r),base)){r->status=RT_PS_GAP;return RT_PS_GAP;}
 while(r->status==RT_PS_ACTIVE&&r->t<RT_PS_MAX_SYMBOLS){
  unsigned prior=r->t;RtPsStatus st=process(r,in,base,final);r->status=(uint8_t)st;
  if(r->status!=RT_PS_ACTIVE||r->t==prior)break;
 }
 if(r->status==RT_PS_ACTIVE&&(final||r->t>=RT_PS_MAX_SYMBOLS))r->status=final?RT_PS_TRUNCATED:RT_PS_TIMEOUT;
 return (RtPsStatus)r->status;
}
