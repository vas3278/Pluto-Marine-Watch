#ifndef TR_AIS_SETTINGS_H
#define TR_AIS_SETTINGS_H
#include <stdbool.h>
#include <stdint.h>
enum { TR_AIS_MENU_BAND=1,TR_AIS_MENU_NOISE,TR_AIS_MENU_FILTER,TR_AIS_MENU_TAP0,TR_AIS_MENU_TAP1,TR_AIS_MENU_TAP2,TR_AIS_MENU_TAP3,TR_AIS_MENU_TAP4,TR_AIS_MENU_RESET };
enum {TR_AIS_RX_A,TR_AIS_RX_B,TR_AIS_RX_SMART};
enum {TR_AIS_RANGE_COUNT=9,TR_AIS_RANGE_AUTO=9,TR_AIS_RANGE_DEFAULT=3};
enum {TR_AIS_LIVE_MENU_RX=1,TR_AIS_LIVE_MENU_SQL,TR_AIS_LIVE_MENU_RANGE,TR_AIS_LIVE_MENU_GAIN};
enum {TR_AIS_GAIN_0,TR_AIS_GAIN_6,TR_AIS_GAIN_12,TR_AIS_GAIN_18,TR_AIS_GAIN_24};
#define TR_AIS_GAIN_DEFAULT TR_AIS_GAIN_18
#define TR_AIS_NOISE_DEFAULT 75u
#define TR_AIS_SQL_DEFAULT 3u
#define TR_AIS_NOISE_NARROW 55u
typedef struct { int16_t tap[5]; uint8_t noise_limit; bool filter; } TrAisBandSettings;
typedef struct { TrAisBandSettings band[2]; bool wide; uint8_t sql,rx_mode,range,gain; } TrAisSettings;
static inline TrAisSettings tr_ais_defaults(void){
 return (TrAisSettings){.band={
  {.tap={-208,107,382,127,-171},.noise_limit=TR_AIS_NOISE_NARROW,.filter=false},
  {.tap={-209,112,379,124,-172},.noise_limit=TR_AIS_NOISE_DEFAULT,.filter=false}},.wide=true,.sql=TR_AIS_SQL_DEFAULT,.rx_mode=TR_AIS_RX_SMART,.range=TR_AIS_RANGE_AUTO,.gain=TR_AIS_GAIN_DEFAULT};
}
static inline int tr_ais_live_setting(const TrAisSettings*a,unsigned j){
 return j==TR_AIS_LIVE_MENU_RX?a->rx_mode:j==TR_AIS_LIVE_MENU_SQL?a->sql:j==TR_AIS_LIVE_MENU_GAIN?a->gain:a->range;
}
static inline bool tr_ais_live_set(TrAisSettings*a,unsigned j,int v){
 if(v<0)return false;
 if(j==TR_AIS_LIVE_MENU_RX&&v<=TR_AIS_RX_SMART)a->rx_mode=(uint8_t)v;
 else if(j==TR_AIS_LIVE_MENU_SQL&&v<=9)a->sql=(uint8_t)v;
 else if(j==TR_AIS_LIVE_MENU_RANGE&&v<=TR_AIS_RANGE_AUTO)a->range=(uint8_t)v;
 else if(j==TR_AIS_LIVE_MENU_GAIN&&v<=TR_AIS_GAIN_24)a->gain=(uint8_t)v;
 else return false;
 return true;
}
static inline int tr_ais_tap_sum(const TrAisBandSettings *a){
 int n=0;for(unsigned i=0;i<5;i++)n+=a->tap[i];return n;
}
static inline bool tr_ais_filter_valid(const TrAisBandSettings *a){
 for(unsigned i=0;i<5;i++)if(a->tap[i]<-1000||a->tap[i]>1000)return false;
 return tr_ais_tap_sum(a)>=64;
}
static inline int tr_ais_setting(const TrAisSettings *a,unsigned j){
 const TrAisBandSettings *b=&a->band[a->wide];
 if(j==TR_AIS_MENU_BAND)return a->wide;
 if(j==TR_AIS_MENU_NOISE)return b->noise_limit;
 if(j==TR_AIS_MENU_FILTER)return b->filter;
 if(j>=TR_AIS_MENU_TAP0&&j<=TR_AIS_MENU_TAP4)return b->tap[j-TR_AIS_MENU_TAP0];
 return 0;
}
static inline bool tr_ais_set(TrAisSettings *a,unsigned j,int v){
 TrAisBandSettings *b=&a->band[a->wide];
 if(j==TR_AIS_MENU_BAND)a->wide=v!=0;
 else if(j==TR_AIS_MENU_NOISE){if(v<0||v>127)return false;b->noise_limit=(uint8_t)v;}
 else if(j==TR_AIS_MENU_FILTER){if(v&&!tr_ais_filter_valid(b))return false;b->filter=v!=0;}
 else if(j>=TR_AIS_MENU_TAP0&&j<=TR_AIS_MENU_TAP4){
  if(v< -1000||v>1000)return false;
  TrAisBandSettings c=*b;c.tap[j-TR_AIS_MENU_TAP0]=(int16_t)v;
  if(c.filter&&!tr_ais_filter_valid(&c))return false;
  *b=c;
 }else if(j==TR_AIS_MENU_RESET){if(v)b[0]=tr_ais_defaults().band[a->wide];}
 else return false;
 return true;
}
#endif
