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
        self._playback_cache=OrderedDict()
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
                channel=h.get("channel"),channel_label=h.get("channel_label"),plan_id=h.get("plan_id"),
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
        """Read a bounded suffix. Keep only validated prefix metadata, not PCM."""
        if not isinstance(ident,str) or not 1<=len(ident)<=128 or not 0<=after<=10000:
            raise ValueError("invalid playback query")
        def error(reason):
            return dict(state="error",reason=reason,next=after,pcm_hex="")
        with closing(self.log.connect()) as db,db:
            db.execute("BEGIN")
            row=db.execute("SELECT cursor,record FROM receiver_log WHERE event_id=? ORDER BY cursor LIMIT 1",(ident,)).fetchone()
            if row is None:return None
            first_cursor,frame=row
            first,_=decode(frame)
            if first.get("type")!="EVENT_START" or first.get("sequence")!=0 or type(first.get("monotonic_sample_index")) is not int:
                return error("incomplete or evicted recording")
            key=(ident,first_cursor,after)
            with self._cache_lock:
                prefix=self._playback_cache.get(key)
            if after==0:
                cursor=first_cursor;pos=1;expected=first["monotonic_sample_index"];count=0;gap=False;ended=False
            elif prefix is not None:
                cursor,pos,expected,count,gap,ended=prefix
            else:
                # A retry may miss the bounded metadata cache. Restart explicitly;
                # do not deliver an unvalidated suffix.
                return error("playback checkpoint expired; restart recording")
            parts=[];size=0;reason=None
            for c,frame in db.execute("SELECT cursor,record FROM receiver_log WHERE event_id=? AND cursor>? ORDER BY cursor LIMIT 128",(ident,cursor)):
                h,p=decode(frame)
                if ended or h.get("sequence")!=pos or any(h.get(k)!=first.get(k) for k in ("device_id","boot_id","event_id","frequency_hz","channel")):
                    return error("invalid event sequence")
                kind=h.get("type")
                if kind=="AUDIO":
                    if (h.get("codec")!="pcm_s16le" or h.get("sample_rate_hz")!=16000 or h.get("channels")!=1 or len(p)%2 or h.get("monotonic_sample_index")!=expected):
                        return error("invalid PCM block")
                    if len(p)>65536:return error("PCM block exceeds budget")
                    if size+len(p)>65536:break
                    parts.append(p);size+=len(p);count+=len(p)//2;expected+=len(p)//2
                elif kind=="GAP":gap=True
                elif kind=="EVENT_END":
                    if h.get("sample_count")!=count or h.get("monotonic_sample_index")!=expected:return error("invalid event end")
                    ended=True;reason=h.get("reason")
                else:return error("unexpected event record")
                cursor=c;pos+=1
            if ended and db.execute("SELECT 1 FROM receiver_log WHERE event_id=? AND cursor>? LIMIT 1",(ident,cursor)).fetchone():
                return error("records after event end")
        with self._cache_lock:
            checkpoint=(ident,first_cursor,pos)
            self._playback_cache[checkpoint]=(cursor,pos,expected,count,gap,ended)
            self._playback_cache.move_to_end(checkpoint)
            while len(self._playback_cache)>512:self._playback_cache.popitem(last=False)
        return dict(state="end" if ended else "open",gap=gap,next=pos,pcm_hex=b"".join(parts).hex(),
                    summary=dict(event_id=ident,frequency_hz=first.get("frequency_hz"),duration_ms=count/16,
                                 channel=first.get("channel"),channel_label=first.get("channel_label"),
                                 plan_id=first.get("plan_id"),
                                 status="gap" if ended and gap else "complete" if ended else "open",reason=reason))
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
            if m and not m.get("stale") and m.get("power_sum",0)>0 and m.get("noise_sum",0)>0:
                import math
                snr=10*math.log10(m["power_sum"]/m["noise_sum"])
            result.append(dict(frequency_hz=f,source=self.device,id=a.get("last_event"),
                state="receiving" if m and m.get("rx_active") else "recorded" if a else "unknown",
                utc=a.get("received_utc"),snr_db=snr,signal_dbfs=None,noise_dbfs=None,simulated=False))
        return result
