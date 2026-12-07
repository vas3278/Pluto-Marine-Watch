"""Shared browser API backed directly by the receiver ring, without a desktop inbox."""
from contextlib import closing
from collections import OrderedDict
from threading import RLock
from .audio_archive import inspect_event, wav_bytes
from protocol.framing import decode
from .receiver_log import CursorExpired

class LocalArchive:
    def __init__(self,log,device,channels,metrics=None):
        self.log=log
        self.device=device
        self.channels=channels
        self.metrics=metrics or (lambda:{})
        self._cache=OrderedDict()
        self._cache_lock=RLock()
    def boundary(self):
        return [dict(source=self.device,archive=self.log.archive_id,cursor=self.log.bounds()["latest"],local_cursor=True)]
    def health(self):
        b=self.log.bounds()
        return dict(sources=self.boundary(),lost_records=0,evicted_through=b["floor"],**b)
    def arrivals(self,after=0,limit=100):
        if after<0:raise ValueError("invalid cursor")
        try:
            rows,watermark=self.log.event_starts(after,limit)
        except CursorExpired as exc:
            return [dict(ordinal=exc.floor,kind="LOSS",lost=exc.floor-after)]
        result=[dict(ordinal=c,first_cursor=c,id=e,source=self.device,archive=self.log.archive_id,
                     frequency_hz=f,kind="VOICE") for c,e,f in rows]
        if watermark>(rows[-1][0] if rows else after):
            result.append(dict(ordinal=watermark,kind="CURSOR"))
        return result
    def records(self,ident):
        return self.log.event_records(ident,max_bytes=4*1024*1024)
    def summary(self,ident):
        # Cache only validated closed events, never open recordings. Cache holds
        # metadata, not audio. Check retention before reusing a cached summary.
        with closing(self.log.connect()) as db,db:
            db.execute("BEGIN")
            row=db.execute("SELECT MIN(cursor),MAX(cursor) FROM receiver_log WHERE event_id=?",(ident,)).fetchone()
        if row[0] is None:return None
        key=(ident,row[0],row[1])
        with self._cache_lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return dict(self._cache[key])
        records=self.records(ident)
        if not records:return None
        h=records[0][0]
        if h.get("type")=="DATA":
            return dict(id=ident,kind="DATA",frequency_hz=h.get("frequency_hz"),device_id=h.get("device_id"),
                format=h.get("format"),start_utc=h.get("start_utc"),status="validated" if h.get("integrity_valid") is True else "unverified",
                playable=False,simulated=h.get("simulated") is True,duration_ms=None)
        summary,_=inspect_event(records)
        result=dict(summary,id=ident,kind="VOICE",simulated=h.get("simulated") is True)
        if summary["playable"] and h.get("cursor")==row[0] and records[-1][0].get("cursor")==row[1]:
            with self._cache_lock:
                self._cache[key]=dict(result)
                self._cache.move_to_end(key)
                while len(self._cache)>256:self._cache.popitem(last=False)
        return result
    def list(self,frequency=None,limit=30):
        result=[]
        for ident in self.log.recent_event_ids(frequency,limit):
            try:
                s=self.summary(ident)
                if s:result.append(s)
            except ValueError:continue
        return result
    def history(self,frequency,anchor=None,direction="latest"):
        if frequency<=0 or direction not in ("latest","older","newer","current"):raise ValueError("invalid history")
        with closing(self.log.connect()) as db:
            if direction=="latest":
                sql="SELECT event_id FROM receiver_log WHERE frequency_hz=? GROUP BY event_id ORDER BY MIN(cursor) DESC"
                args=(frequency,)
            else:
                first=db.execute("SELECT MIN(cursor) FROM receiver_log WHERE frequency_hz=? AND event_id=?",(frequency,anchor)).fetchone()[0]
                if first is None:raise ValueError("anchor expired")
                op,order={"older":("<","DESC"),"newer":(">","ASC"),"current":("=","ASC")}[direction]
                sql=f"SELECT event_id FROM receiver_log WHERE frequency_hz=? GROUP BY event_id HAVING MIN(cursor) {op} ? ORDER BY MIN(cursor) {order}"
                args=(frequency,first)
            # Fetch identities only, then read one event at a time outside snapshot.
            ids=[r[0] for r in db.execute(sql,args)]
        for ident in ids:
            try:s=self.summary(ident)
            except ValueError:continue
            if s and s["playable"]:return s
        return None
    def playback(self,ident,after=0):
        if not 0<=after<=10000:raise ValueError("invalid sequence")
        records=self.records(ident)
        if not records:return None
        s,_=inspect_event(records)
        if s["status"]=="incomplete" or after>len(records):
            return dict(state="error",reason="incomplete or evicted recording",next=after,pcm_hex="")
        pos=after;parts=[];size=0
        for h,p in records[after:]:
            if h["type"]=="AUDIO":
                if size+len(p)>65536:break
                parts.append(p);size+=len(p)
            pos+=1
        return dict(state="end" if pos==len(records) and s["status"] in ("complete","gap") else "open",
                    gap=s["status"]=="gap",next=pos,pcm_hex=b"".join(parts).hex(),summary=s)
    def audio(self,ident):
        records=self.records(ident)
        if not records:return None
        s,pcm=inspect_event(records,True)
        if pcm is None:raise ValueError("not playable")
        return wav_bytes(pcm)
    def activity(self):
        activity=self.log.channel_activity();metrics=self.metrics();result=[]
        for c in self.channels:
            f=c["frequency_hz"];a=activity.get(f,{});m=metrics.get(f)
            if not a and m is None:continue
            snr=None
            if m and m.get("power_sum",0)>0 and m.get("noise_sum",0)>0:
                import math
                snr=10*math.log10(m["power_sum"]/m["noise_sum"])
            result.append(dict(frequency_hz=f,source=self.device,id=a.get("last_event"),
                state="receiving" if m and m.get("rx_active") else "recorded" if a else "unknown",
                utc=a.get("received_utc"),snr_db=snr,signal_dbfs=None,noise_dbfs=None,simulated=False))
        return result
