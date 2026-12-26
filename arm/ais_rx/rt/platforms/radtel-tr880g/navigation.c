#include "navigation.h"
#include <math.h>
#include <string.h>
#define PI 3.14159265358979323846
#define EARTH_M 6371008.8
static bool fresh(const RtFix *f,uint32_t now,uint32_t limit){return rt_fix_valid(f)&&(uint32_t)(now-f->ms)<=limit;}
bool rt_fix_valid(const RtFix *f){return f&&f->valid&&f->lat_e7>=-900000000&&f->lat_e7<=900000000&&f->lon_e7>=-1800000000&&f->lon_e7<=1800000000;}
static bool moving(const RtFix *f){return f->motion_valid&&f->cog_cdeg<36000&&f->sog_ckn>=100&&f->sog_ckn<=10220;}
static bool emergency(RtTargetKind k){return k!=RT_TARGET_SHIP;}
static RtTargetKind kind_for(uint32_t id){unsigned p=id/1000000u;return p==970?RT_TARGET_SART:p==972?RT_TARGET_MOB:p==974?RT_TARGET_EPIRB:RT_TARGET_SHIP;}
static int find(const RtNav*n,uint32_t id){for(unsigned i=0;i<n->count;i++)if(n->targets[i].mmsi==id)return (int)i;return -1;}
void rt_nav_init(RtNav*n){memset(n,0,sizeof *n);}
bool rt_nav_own(RtNav*n,const RtFix*f){if(!f)return false;if(n->own.valid&&(int32_t)(f->ms-n->own.ms)<0)return false;n->own=*f;n->own.valid=rt_fix_valid(f);return n->own.valid;}
static bool selected_emergency(const RtNav*n){int i=find(n,n->selected);return n->search==RT_SEARCH_AIS&&i>=0&&emergency(n->targets[i].kind);}
bool rt_nav_ingest(RtNav*n,const RtTarget*t,uint32_t now){
 if(!t||!t->mmsi||t->mmsi>999999999u||!fresh(&t->fix,now,RT_TARGET_AGE_MS))return false;
 RtTarget v=*t;v.kind=kind_for(v.mmsi);v.name[20]=0;
 int i=find(n,v.mmsi);bool new_alarm=i<0||!fresh(&n->targets[i].fix,now,RT_TARGET_AGE_MS);
 if(i>=0&&(int32_t)(v.fix.ms-n->targets[i].fix.ms)<0)return false;
 if(i<0){
  if(n->count<RT_NAV_CAP)i=n->count++;
  else{uint32_t oldest=0;for(unsigned j=0;j<n->count;j++){
    RtTarget *a=&n->targets[j];if(n->search==RT_SEARCH_AIS&&a->mmsi==n->selected)continue;
    if(emergency(a->kind)&&fresh(&a->fix,now,RT_TARGET_AGE_MS))continue;
    uint32_t age=now-a->fix.ms;if(i<0||age>oldest){i=(int)j;oldest=age;}
   }if(i<0)return false;
  }
 }
 if(!v.name[0]&&n->targets[i].mmsi==v.mmsi)memcpy(v.name,n->targets[i].name,sizeof v.name);
 n->targets[i]=v;
 if(emergency(v.kind)&&new_alarm){n->alarm=true;n->alarm_mmsi=v.mmsi;if(!selected_emergency(n)){n->search=RT_SEARCH_AIS;n->selected=v.mmsi;}}
 return true;
}
bool rt_nav_mark(RtNav*n,uint32_t now){if(!fresh(&n->own,now,RT_FIX_AGE_MS)||selected_emergency(n))return false;n->point=n->own;n->search=RT_SEARCH_POINT;n->selected=0;return true;}
bool rt_nav_select(RtNav*n,uint32_t id,uint32_t now){int i=find(n,id);if(i<0||!fresh(&n->targets[i].fix,now,RT_TARGET_AGE_MS))return false;if(selected_emergency(n)&&!emergency(n->targets[i].kind))return false;n->search=RT_SEARCH_AIS;n->selected=id;return true;}
void rt_nav_ack(RtNav*n){n->alarm=false;}
bool rt_nav_clear_search(RtNav*n){if(n->alarm)return false;n->search=RT_SEARCH_NONE;n->selected=0;return true;}
static void geometry(const RtFix*a,const RtFix*b,double *distance,double *bearing){
 const double k=PI/1800000000.0;
 double x=a->lat_e7*k,y=b->lat_e7*k,dl=((double)b->lon_e7-a->lon_e7)*k;
 double h=sin((y-x)/2),j=sin(dl/2);h=h*h+cos(x)*cos(y)*j*j;
 if(h<0)h=0;
 if(h>1)h=1;
 *distance=2*EARTH_M*atan2(sqrt(h),sqrt(1-h));
 *bearing=atan2(sin(dl)*cos(y),cos(x)*sin(y)-sin(x)*cos(y)*cos(dl));
}
static uint16_t angle(double rad){long a=lround(rad*18000/PI);return (uint16_t)((a%36000+36000)%36000);}
bool rt_nav_solution(const RtNav*n,uint32_t now,RtSolution*out){
 memset(out,0,sizeof *out);if(!fresh(&n->own,now,RT_FIX_AGE_MS))return false;
 const RtFix*t=0;
 if(n->search==RT_SEARCH_POINT)t=&n->point;
 else if(n->search==RT_SEARCH_AIS){int i=find(n,n->selected);if(i>=0&&fresh(&n->targets[i].fix,now,RT_TARGET_AGE_MS))t=&n->targets[i].fix;}
 if(!rt_fix_valid(t))return false;
 double dist,brg;geometry(&n->own,t,&dist,&brg);out->distance_m=(uint32_t)lround(dist);out->bearing_cdeg=angle(brg);out->age_ms=now-t->ms;out->valid=true;
 if(dist>=1&&moving(&n->own)){int a=(int)out->bearing_cdeg-n->own.cog_cdeg;out->relative_cdeg=(int16_t)((a+54000)%36000-18000);out->relative_valid=true;}
 if(dist>=1&&n->own.motion_valid&&n->own.cog_cdeg<36000&&n->own.sog_ckn<=10220&&(n->search==RT_SEARCH_POINT||(t->motion_valid&&t->cog_cdeg<36000&&t->sog_ckn<=10220))){
  double own=n->own.sog_ckn*0.514444*cos(n->own.cog_cdeg*PI/18000-brg);
  double other=n->search==RT_SEARCH_POINT?0:t->sog_ckn*0.514444*cos(t->cog_cdeg*PI/18000-brg);
  out->closing_cms=(int16_t)lround(own-other);out->radial_valid=true;
 }return true;
}
unsigned rt_nav_rank(const RtNav*n,uint32_t now,uint8_t out[RT_NAV_CAP]){
 if(!fresh(&n->own,now,RT_FIX_AGE_MS))return 0;
 double dist[RT_NAV_CAP];unsigned count=0;
 for(unsigned i=0;i<n->count;i++)if(fresh(&n->targets[i].fix,now,RT_TARGET_AGE_MS)){
  double d,b;geometry(&n->own,&n->targets[i].fix,&d,&b);dist[i]=d;
  unsigned j=count;while(j&&dist[out[j-1]]>d){out[j]=out[j-1];j--;}out[j]=(uint8_t)i;count++;
 }return count;
}
