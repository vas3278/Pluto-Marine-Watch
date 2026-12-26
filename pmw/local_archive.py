"""Shared browser API backed directly by the receiver ring, without a desktop inbox."""
from contextlib import closing
from copy import copy
from collections import OrderedDict
from threading import RLock
from .audio_archive import EventInspector, inspect_event, wav_bytes, presentation_markers, presentation_pcm, presentation_tail
from protocol.framing import decode
from .receiver_log import CursorExpired
from .plan_builder import route_kind
import math

class ReceiverBusy(RuntimeError):
    pass


class LocalArchive:
    def __init__(self,log,device,channels,metrics=None,should_yield=None):
        self.log=log
        self.device=device
        self.channels=channels
        self.metrics=metrics or (lambda:{})
        self.should_yield=should_yield or (lambda:False)
        self._cache=OrderedDict()
        self._cache_lock=RLock()
        self._playback_cache=OrderedDict()
        self._candidate_cache=OrderedDict()
    def boundary(self):
        return [dict(source=self.device,archive=self.log.archive_id,cursor=self.log.bounds()["latest"],local_cursor=True)]
    def health(self):
        b=self.log.bounds()
        return dict(sources=[dict(source=self.device,archive=self.log.archive_id,cursor=b["latest"],local_cursor=True)],lost_records=0,evicted_through=b["floor"],**b)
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
    def _check_pressure(self):
        if self.should_yield():
            raise ReceiverBusy()

    def records(self,ident):
        if not isinstance(ident,str) or not 1<=len(ident)<=128:
            raise ValueError("invalid event id")
        with closing(self.log.connect_read()) as db:
            rows=[];used=0
            for i,(frame,) in enumerate(db.execute("SELECT record FROM receiver_log WHERE event_id=? ORDER BY cursor",(ident,))):
                if i and i%16==0:self._check_pressure()
                used+=len(frame)
                if used>4*1024*1024:raise ValueError("event exceeds read budget")
                rows.append(decode(bytes(frame)))
            return rows
    def summary(self,ident):
        # Cache validated metadata only for an unchanged retained cursor range.
        # A new audio block, close, or eviction changes the key.
        with closing(self.log.connect_read()) as db,db:
            db.execute("BEGIN")
            row=db.execute("SELECT MIN(cursor),MAX(cursor) FROM receiver_log WHERE event_id=?",(ident,)).fetchone()
            generation=db.execute("SELECT archive_id FROM archive_identity WHERE singleton=1").fetchone()[0]
            return self._summary(db,ident,row,generation)

    def _save_checkpoint(self,key,cursor,used,inspector):
        if inspector.first.get("cursor")!=key[1] or inspector.last.get("cursor")!=cursor:
            return
        with self._cache_lock:
            newer=self._cache.get(key)
            if newer is None or newer[0]<=cursor:
                self._cache[key]=(cursor,used,inspector)
                self._cache.move_to_end(key)
                while len(self._cache)>256:self._cache.popitem(last=False)

    def _summary(self,db,ident,row,generation):
        first_cursor,last_cursor=row
        if first_cursor is None:
            return None
        # The ring deletes only its oldest prefix and never rewrites retained
        # records. A changed minimum therefore invalidates this checkpoint,
        # whereas an advanced maximum only needs strict suffix validation.
        key=(ident,first_cursor,generation)
        with self._cache_lock:
            saved=self._cache.get(key)
            if saved is not None and saved[0]<=last_cursor:
                self._cache.move_to_end(key)
            else:
                saved=None
        if saved is None:
            cursor,used,inspector=first_cursor-1,0,EventInspector()
        else:
            cursor,used,inspector=saved
            if cursor<last_cursor:
                inspector=copy(inspector)
        if cursor<last_cursor:
            for i,(c,frame) in enumerate(db.execute("""SELECT cursor,record FROM receiver_log
                         WHERE event_id=? AND cursor>? AND cursor<=? ORDER BY cursor""",
                         (ident,cursor,last_cursor))):
                if i and i%16==0 and self.should_yield():
                    # Only publish validated checkpoint state, never a partial
                    # summary or playable response. Resume within the same
                    # retained range on the next request.
                    self._save_checkpoint(key,cursor,used,inspector)
                    raise ReceiverBusy()
                used+=len(frame)
                if used>4*1024*1024:
                    raise ValueError("event exceeds read budget")
                h,payload=decode(bytes(frame))
                inspector.feed(h,payload)
                cursor=c
            if cursor!=last_cursor or inspector.first is None:
                return None
            self._save_checkpoint(key,cursor,used,inspector)
        h=inspector.first
        if h.get("type")=="DATA":
            return dict(id=ident,kind="DATA",frequency_hz=h.get("frequency_hz"),device_id=h.get("device_id"),
                channel=h.get("channel"),channel_label=h.get("channel_label"),plan_id=h.get("plan_id"),
                format=h.get("format"),start_utc=h.get("start_utc"),status="validated" if h.get("integrity_valid") is True else "unverified",
                playable=False,simulated=h.get("simulated") is True,duration_ms=None)
        return dict(inspector.summary(),id=ident,kind="VOICE",simulated=h.get("simulated") is True)

    def _candidates(self,db,frequency,limit,generation,floor,latest):
        """Tail-only refresh of the exact last-N distinct event IDs.

        The archive is append-only with prefix deletion. If a previously
        omitted ID's latest cursor was older than the last candidate, it
        cannot survive eviction of that candidate or outrank retained ones.
        A new record makes the ID visible in the suffix regardless.
        """
        key=(generation,frequency,limit)
        with self._cache_lock:
            saved=self._candidate_cache.get(key)
        if saved is not None and saved[0]<=floor and saved[1]<=latest:
            old_floor,old_latest,old_ids=saved
        else:
            old_latest=floor;old_ids=()
        ids={}
        where="AND frequency_hz=?" if frequency is not None else ""
        args=(max(floor,old_latest),latest)+( (frequency,) if frequency is not None else ())
        if latest>args[0]:
            for i,(ident,cursor) in enumerate(db.execute(
                f"SELECT event_id,cursor FROM receiver_log WHERE cursor>? AND cursor<=? {where} ORDER BY cursor DESC",args)):
                if i and i%128==0:self._check_pressure()
                ids.setdefault(ident,cursor)
                if len(ids)>=limit:break
        for ident,cursor in old_ids:
            if len(ids)>=limit:break
            if cursor>floor:ids.setdefault(ident,cursor)
        result=tuple(ids.items())
        with self._cache_lock:
            current=self._candidate_cache.get(key)
            if current is None or (current[0]<=floor and current[1]<=latest):
                self._candidate_cache[key]=(floor,latest,result)
                self._candidate_cache.move_to_end(key)
                while len(self._candidate_cache)>32:self._candidate_cache.popitem(last=False)
        return result

    def list(self,frequency=None,limit=30):
        if type(limit) is not int or not 1<=limit<=500:
            raise ValueError("invalid limit")
        if frequency is not None and (type(frequency) is not int or frequency<=0):
            raise ValueError("invalid frequency")
        result=[]
        # Read identity, floor and latest within the same SQL snapshot as
        # candidate and record validation; no stale bounds shortcut.
        with closing(self.log.connect_read()) as db,db:
            db.execute("BEGIN")
            generation,floor,latest=db.execute("""SELECT archive_id,floor,
                COALESCE((SELECT MAX(cursor) FROM receiver_log),floor)
                FROM archive_identity,receiver_state WHERE archive_identity.singleton=1 AND receiver_state.singleton=1""").fetchone()
            for ident,last in self._candidates(db,frequency,limit,generation,floor,latest):
                self._check_pressure()
                if frequency is None:
                    first=db.execute("SELECT MIN(cursor) FROM receiver_log WHERE event_id=?",(ident,)).fetchone()[0]
                else:
                    # Frequency chooses candidates, never a partial event.
                    first,last=db.execute("""SELECT
                        (SELECT MIN(cursor) FROM receiver_log WHERE event_id=?),
                        (SELECT MAX(cursor) FROM receiver_log WHERE event_id=?)""",(ident,ident)).fetchone()
                try:
                    summary=self._summary(db,ident,(first,last),generation)
                    if summary:result.append(summary)
                except ValueError:
                    continue
        return result

    def history(self,frequency,anchor=None,direction="latest"):
        if frequency<=0 or direction not in ("latest","older","newer","current"):raise ValueError("invalid history")
        with closing(self.log.connect_read()) as db:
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
            self._check_pressure()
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
        with closing(self.log.connect_read()) as db,db:
            db.execute("BEGIN")
            row=db.execute("SELECT cursor,record FROM receiver_log WHERE event_id=? ORDER BY cursor LIMIT 1",(ident,)).fetchone()
            if row is None:return None
            first_cursor,frame=row
            first,_=decode(frame)
            if first.get("type")!="EVENT_START" or first.get("sequence")!=0 or type(first.get("monotonic_sample_index")) is not int:
                return error("incomplete or evicted recording")
            generation=db.execute("SELECT archive_id FROM archive_identity WHERE singleton=1").fetchone()[0]
            key=(ident,first_cursor,after,generation)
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
            parts=[];size=0;reason=None;terminal_header=None
            for i,(c,frame) in enumerate(db.execute("SELECT cursor,record FROM receiver_log WHERE event_id=? AND cursor>? ORDER BY cursor LIMIT 128",(ident,cursor))):
                if i and i%16==0:self._check_pressure()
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
                    ended=True;reason=h.get("reason");terminal_header=h
                else:return error("unexpected event record")
                cursor=c;pos+=1
            if ended and db.execute("SELECT 1 FROM receiver_log WHERE event_id=? AND cursor>? LIMIT 1",(ident,cursor)).fetchone():
                return error("records after event end")
        with self._cache_lock:
            checkpoint=(ident,first_cursor,pos,generation)
            self._playback_cache[checkpoint]=(cursor,pos,expected,count,gap,ended)
            self._playback_cache.move_to_end(checkpoint)
            while len(self._playback_cache)>512:self._playback_cache.popitem(last=False)
        return dict(state="end" if ended else "open",gap=gap,next=pos,pcm_hex=b"".join(parts).hex(),
                    summary=dict(event_id=ident,frequency_hz=first.get("frequency_hz"),duration_ms=count/16,**presentation_markers(first),
                                 channel=first.get("channel"),channel_label=first.get("channel_label"),
                                 plan_id=first.get("plan_id"),
                                 status="gap" if ended and gap else "complete" if ended else "open",reason=reason,
                                 **presentation_tail(first,terminal_header,count,"complete" if ended and not gap else "gap")))
    def audio(self,ident,presentation=False):
        records=self.records(ident)
        if not records:return None
        s,pcm=inspect_event(records,True)
        if pcm is None:raise ValueError("not playable")
        return wav_bytes(presentation_pcm(pcm,s) if presentation else pcm)
    def activity(self):
        activity=self.log.channel_activity();metrics=self.metrics();result=[]
        for c in self.channels:
            f=c["frequency_hz"];a=activity.get(f,{});m=metrics.get(f)
            if not a and m is None:continue
            kind=c.get("kind") or route_kind(c["mode"])
            valid=bool(m and not m.get("stale"))
            raw=None;above_floor=None;sql_open=None;sql_mode=None
            if valid:
                power=m.get("power_sum",0);noise=m.get("noise_sum",0)
                if power>0 and noise>0:raw=10*math.log10(power/noise)
                if kind=="voice":
                    sql_mode=m.get("bench_sql_state","hardware")
                    value=m.get("effective_rx_active") if "effective_rx_active" in m else m.get("rx_active")
                    if type(value) is bool:sql_open=value
                    floor=m.get("calibration_floor_power_sum")
                    if power>0 and floor and floor>0:above_floor=10*math.log10(power/floor)
            result.append(dict(frequency_hz=f,source=self.device,id=a.get("last_event"),
                state="receiving" if sql_open is True else "recorded" if a else "unknown",
                utc=a.get("received_utc"),snr_db=None,raw_fpga_snr_db=raw,
                raw_fpga_rx_active=m.get("rx_active") if valid else None,
                above_floor_db=above_floor,sql_open=sql_open,sql_mode=sql_mode,
                fm_noise_dbfs=m.get("fm_noise_dbfs") if valid else None,
                noise_fraction=m.get("noise_fraction") if valid else None,
                modulation_dbfs=m.get("modulation_dbfs") if valid else None,
                modulation_envelope_delta=m.get("modulation_envelope_delta") if valid else None,
                sql_last_close_reason=m.get("sql_last_close_reason") if valid else None,
                route_kind=kind,history_present=bool(a),metric_stale=not valid,
                signal_dbfs=None,noise_dbfs=None,simulated=False))
        return result
