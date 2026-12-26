#include "ais_model.h"
#include <math.h>
#include <string.h>
#define PI 3.14159265358979323846
static bool alarm(uint32_t m){unsigned p=m/1000000;return p==970||p==972||p==974;}
static bool fresh(const RtFix*f,uint32_t now,uint32_t age){return rt_fix_valid(f)&&now-f->ms<=age;}
static bool velocity(const RtFix*f,bool sv,bool cv,float*x,float*y){
 *x=*y=0;if(!sv||f->sog_ckn>10220)return false;
 if(!f->sog_ckn)return true;
 if(!cv||f->cog_cdeg>=36000)return false;
 double a=f->cog_cdeg*PI/18000;*x=(float)(sin(a)*f->sog_ckn/6000);*y=(float)(cos(a)*f->sog_ckn/6000);return true;
}
bool rt_ais_ingest(RtAisStore*s,const RtAisMessage*m,uint32_t now){
 if(!m||!m->mmsi||m->mmsi>999999999u)return false;
 int k=-1;for(unsigned i=0;i<RT_NAV_CAP;i++)if(s->records[i].mmsi==m->mmsi){k=(int)i;break;}
 if(k<0){for(unsigned i=0;i<RT_NAV_CAP;i++)if(!s->records[i].mmsi){k=(int)i;break;}}
 bool usable=m->position&&fresh(&m->fix,now,RT_TARGET_AGE_MS);
 if(k<0){uint32_t oldest=0;for(unsigned i=0;i<RT_NAV_CAP;i++){RtAisRecord*a=&s->records[i];if(a->emergency)continue;if(!alarm(m->mmsi)&&!usable&&fresh(&a->fix,now,RT_TARGET_AGE_MS))continue;uint32_t age=now-a->last_rx_ms;if(k<0||age>oldest){k=(int)i;oldest=age;}}}
 if(k<0)return false;
 RtAisRecord*a=&s->records[k];if(a->mmsi!=m->mmsi){memset(a,0,sizeof *a);a->mmsi=m->mmsi;a->emergency=alarm(m->mmsi);a->first_ms=now;}
 /* A new radio contact does not refresh its last geographical fix. */
 a->last_rx_ms=now;
 if(m->named&&m->name[0]){memcpy(a->name,m->name,20);a->name[20]=0;}
 if(!m->position||!rt_fix_valid(&m->fix))return m->named||a->emergency;
 if(!fresh(&m->fix,now,RT_TARGET_AGE_MS)||(a->fix.valid&&(int32_t)(m->fix.ms-a->fix.ms)<0))return false;
 a->fix=m->fix;a->sog_valid=m->sog_valid;a->cog_valid=m->cog_valid;return true;
}
static void pos(const RtFix*a,const RtFix*b,float*x,float*y){
 double k=PI/1800000000.,lat=a->lat_e7*k,lat2=b->lat_e7*k,dl=remainder(((double)b->lon_e7-a->lon_e7)*k,2*PI);
 double h=sin((lat2-lat)/2),j=sin(dl/2);h=h*h+cos(lat)*cos(lat2)*j*j;h=fmax(0,fmin(1,h));
 double d=2*6371008.8/1852*atan2(sqrt(h),sqrt(1-h));
 double b0=atan2(sin(dl)*cos(lat2),cos(lat)*sin(lat2)-sin(lat)*cos(lat2)*cos(dl));
 *x=(float)(d*sin(b0));*y=(float)(d*cos(b0));
}
static int rank(const RtAisRow*r){return r->flags&1?0:r->flags&2?1:r->flags&4?2:r->flags&8?3:4;}
static bool before(const RtAisRow*a,const RtAisRow*b,const RtAisStore*s,uint32_t now){
 int x=rank(a),y=rank(b);if(x!=y)return x<y;
 if(x==0&&a->first_age_ms!=b->first_age_ms)return a->first_age_ms>b->first_age_ms;
 if(x==1&&a->xing_min!=b->xing_min)return a->xing_min<b->xing_min;
 if(x==2&&a->cpa_m!=b->cpa_m)return a->cpa_m<b->cpa_m;
 if(a->distance_m!=b->distance_m)return a->distance_m<b->distance_m;
 if(a->stale!=b->stale)return !a->stale;
 if(a->stale&&x==4){
  uint32_t age=now-s->records[a->slot].last_rx_ms,other=now-s->records[b->slot].last_rx_ms;
  if(age!=other)return age<other;
 }
 return a->mmsi<b->mmsi;
}
void rt_ais_analyze(const RtAisStore*s,uint32_t now,RtAisPolicy policy,RtAisView*out){
 memset(out,0,sizeof *out);memset(out->top,255,2);memset(out->leaders,255,4);
 const RtFix*own=&s->own;out->own_fix=fresh(own,now,RT_FIX_AGE_MS);
 out->own_motion=out->own_fix&&velocity(own,own->motion_valid,own->motion_valid,&out->own_vx,&out->own_vy);
 for(unsigned i=0;i<RT_NAV_CAP;i++){
  const RtAisRecord*a=&s->records[i];if(!a->mmsi)continue;
  const RtFix*t=&a->fix;bool live=fresh(t,now,RT_TARGET_AGE_MS);
  if(!live&&!a->emergency&&now-a->last_rx_ms>RT_TARGET_AGE_MS)continue;
  RtAisRow*r=&out->rows[out->count++];r->mmsi=a->mmsi;r->slot=(uint8_t)i;r->first_age_ms=now-a->first_ms;r->stale=!live;r->distance_m=UINT32_MAX;r->cpa_m=INFINITY;r->tcpa_min=INFINITY;r->xing_min=INFINITY;
  if(a->emergency)r->flags|=RT_AIS_ALARM;
  if(out->own_fix&&(live||a->emergency)&&rt_fix_valid(t)){
   r->position=true;pos(own,t,&r->x,&r->y);float dist=hypotf(r->x,r->y);r->distance_m=(uint32_t)lroundf(dist*1852);
   if(dist>=1.f/1852){r->bearing_valid=true;r->bearing_cdeg=(uint16_t)((lroundf(atan2f(r->x,r->y)*18000/PI)+36000)%36000);}
  }
  if(live){r->sog_valid=a->sog_valid;r->sog_ckn=t->sog_ckn;r->motion=velocity(t,a->sog_valid,a->cog_valid,&r->vx,&r->vy);}
  if(!r->position||!live||!out->own_motion||!r->motion||policy.horizon_min<=0)continue;
  float age=(now-t->ms)/60000.f,oa=(now-own->ms)/60000.f;
  float x=r->x+r->vx*age-out->own_vx*oa,y=r->y+r->vy*age-out->own_vy*oa;
  float vx=r->vx-out->own_vx,vy=r->vy-out->own_vy,q=vx*vx+vy*vy;
  if(q>1e-12f){float tm=-(x*vx+y*vy)/q;if(tm>0&&tm<=policy.horizon_min){r->tcpa_min=tm;r->cpa_m=1852*hypotf(x+vx*tm,y+vy*tm);r->flags|=RT_AIS_CPA;}}
  float det=out->own_vx*r->vy-out->own_vy*r->vx;
  if(fabsf(det)>1e-9f){float t1=(x*r->vy-y*r->vx)/det,t2=(x*out->own_vy-y*out->own_vx)/det;
   if(t1>0&&t2>0&&t1<=policy.horizon_min&&t2<=policy.horizon_min&&fabsf(t1-t2)<=policy.cross_delta_min&&r->cpa_m<=policy.cross_cpa_m){r->xing_min=t1;r->flags|=RT_AIS_XING;}}
 }
 for(unsigned i=0;i<out->count;i++){RtAisRow*r=&out->rows[i];uint8_t*l=out->leaders;
  if((r->flags&1)&&(l[0]==255||before(r,&out->rows[l[0]],s,now)))l[0]=(uint8_t)i;
  if((r->flags&2)&&(l[1]==255||r->xing_min<out->rows[l[1]].xing_min))l[1]=(uint8_t)i;
  if((r->flags&4)&&(l[2]==255||r->cpa_m<out->rows[l[2]].cpa_m))l[2]=(uint8_t)i;
  if(!r->stale&&r->position&&!(r->flags&1)&&(l[3]==255||r->distance_m<out->rows[l[3]].distance_m))l[3]=(uint8_t)i;
 }
 for(unsigned i=0;i<out->count;i++){RtAisRow*r=&out->rows[i];r->flags&=RT_AIS_ALARM;if(i==out->leaders[1])r->flags|=2;if(i==out->leaders[2])r->flags|=4;if(i==out->leaders[3])r->flags|=8;
  unsigned j=i;while(j&&before(r,&out->rows[out->order[j-1]],s,now)){out->order[j]=out->order[j-1];j--;}out->order[j]=(uint8_t)i;
 }
 for(unsigned i=0;i<2&&i<out->count;i++)out->top[i]=out->order[i];
}
float rt_ais_exit(float x,float y,float vx,float vy,float r){
 float a=vx*vx+vy*vy,b=x*vx+y*vy,c=r*r-x*x-y*y;
 if(!isfinite(a)||!isfinite(b)||!isfinite(c)||r<=0||a<=0||c<0)return INFINITY;
 return fmaxf(0,(sqrtf(fmaxf(0,b*b+a*c))-b)/a);
}
float rt_ais_horizon(const RtAisView*v,float r){
 if(!v->own_fix||r<=0)return NAN;
 float t=v->own_motion?rt_ais_exit(0,0,v->own_vx,v->own_vy,r):INFINITY;
 for(unsigned i=0;i<v->count;i++){const RtAisRow*a=&v->rows[i];if(!a->position||!a->motion||a->stale)continue;
  bool limit=i==v->leaders[0]||i==v->leaders[1]||i==v->leaders[2]||((a->flags&1)&&(i==v->top[0]||i==v->top[1]));
  if(limit)t=fminf(t,rt_ais_exit(a->x,a->y,a->vx,a->vy,r));
 }
 if(!isfinite(t))return NAN;
 return t>=5?floorf(t/5)*5:t>=1?floorf(t):floorf(t*60)/60;
}
bool rt_ais_clip(float r,float*x,float*y,float*ex,float*ey){
 float dx=*ex-*x,dy=*ey-*y,a=dx*dx+dy*dy,b=*x*dx+*y*dy,c=(*x)*(*x)+(*y)*(*y)-r*r;
 if(r<=0)return false;
 if(a==0)return c<=0;
 float d=b*b-a*c;if(d<0)return false;
 float lo=fmaxf(0,(-b-sqrtf(d))/a),hi=fminf(1,(-b+sqrtf(d))/a);
 if(lo>hi)return false;
 *ex=*x+hi*dx;*ey=*y+hi*dy;*x+=lo*dx;*y+=lo*dy;return true;
}


/* The display range does not filter the analyzer or its CPA/TCPA results.
 * Use squared physical distances for the 94% zoom-out and 84% zoom-in
 * thresholds; the latter avoids jitter near a scale boundary. */
float rt_ais_range_nm(unsigned i){
 static const float nm[RT_AIS_RANGE_COUNT]={.25f,.5f,1,2,3,4,5,10,20};
 return nm[i<RT_AIS_RANGE_COUNT?i:RT_AIS_RANGE_DEFAULT];
}
unsigned rt_ais_range_update(RtAisRange*r,unsigned selected,const RtAisView*v,uint32_t now,bool*outside){
 if(r->effective>=RT_AIS_RANGE_COUNT)r->effective=RT_AIS_RANGE_DEFAULT;
 float far2=0;bool have=false;
 if(v->own_fix)for(unsigned i=0;i<v->count;i++){
  const RtAisRow*a=&v->rows[i];
  if(a->stale||!a->position)continue;
  float d=a->x*a->x+a->y*a->y;
  if(isfinite(d)){have=true;if(d>far2)far2=d;}
 }
 if(selected<RT_AIS_RANGE_COUNT){r->effective=(uint8_t)selected;r->down_to=RT_AIS_RANGE_AUTO;}
 else if(!have)r->down_to=RT_AIS_RANGE_AUTO;
 else{
  unsigned up=0,down=0;
  while(up+1u<RT_AIS_RANGE_COUNT){float b=rt_ais_range_nm(up)*.94f;if(far2<=b*b)break;up++;}
  while(down+1u<RT_AIS_RANGE_COUNT){float b=rt_ais_range_nm(down)*.84f;if(far2<=b*b)break;down++;}
  if(up>r->effective){r->effective=(uint8_t)up;r->down_to=RT_AIS_RANGE_AUTO;}
  else if(down<r->effective){
   if(r->down_to!=down){r->down_to=(uint8_t)down;r->down_since=now;}
   else if(now-r->down_since>=10000u){r->effective=(uint8_t)down;r->down_to=RT_AIS_RANGE_AUTO;}
  }else r->down_to=RT_AIS_RANGE_AUTO;
 }
 float radius=rt_ais_range_nm(r->effective);
 if(outside)*outside=have&&far2>radius*radius;
 return r->effective;
}

