"""Bounded RAM-only journal and exact ENOBUFS eligibility; no hardware control."""
import errno,json,os,stat,tempfile,time,copy,math
from pathlib import Path

PATH=Path("/run/pmw-bench/recovery.json")
COOLDOWN=600
MAX_BACKOFF=3600
HISTORY_LIMIT=8
MAX_JOURNAL_BYTES=131072


def eligible(h,cap):
    if not isinstance(h,dict):return False
    pages=h.get("dma_reader_pages_read")
    return (h.get("radio")=="adapter_error" and h.get("recovery_ready") is True
        and h.get("recovery_reason")=="native_enobufs"
        and h.get("dma_reader_backend")=="native" and h.get("dma_backend")=="native"
        and h.get("dma_reader_sticky_errno")==errno.ENOBUFS
        and h.get("dma_reader_queued")==0 and type(pages) is int and pages>0
        and h.get("dma_reader_pages_delivered")==pages
        and isinstance(h.get("boot_id"),str) and bool(h["boot_id"])
        and isinstance(h.get("plan_id"),str) and bool(h["plan_id"])
        and isinstance(h.get("squelch"),dict) and type(h["squelch"].get("enabled")) is bool
        and type(h.get("ais_requested")) is bool
        and (not h["ais_requested"] or h["squelch"]["enabled"])
        and (cap is None or cap.get("state") in ("complete","error")))

def failure_key(h):
    # boot_id is the receiver-process generation, not the physical boot.
    return dict(boot_id=h["boot_id"],plan_id=h["plan_id"],epoch=h.get("epoch"),
                accepted_pages=h["dma_reader_pages_delivered"],
                calibrated=h["squelch"]["enabled"],ais_requested=h["ais_requested"])

def bounded_value(v,depth=0):
    if depth>5:return None
    if isinstance(v,dict):
        return {str(k)[:80]:bounded_value(x,depth+1) for k,x in list(v.items())[:32]}
    if isinstance(v,list):return [bounded_value(x,depth+1) for x in v[-64:]]
    if isinstance(v,str):return v[:512]
    if v is None or type(v) in (bool,int):return v
    if type(v) is float and math.isfinite(v):return v
    return None

def incident(h,now):
    keys=("ingest_blocks","digital_iq_samples","last_error","ingest_timing","ingest_history",
          "ingest_timing_history","archive_backend","archive_pending_records","archive_pending_bytes",
          "archive","dma_reader_stats_age_ms")
    evidence={k:bounded_value(v) for k,v in h.items() if k in keys or k.startswith("dma_reader_")}
    # Maintain a deterministic bounded representation even if telemetry expands.
    if len(json.dumps(evidence))>15000:
        evidence={k:v for k,v in evidence.items() if "history" not in k}
        evidence["history_omitted_due_to_size"]=True
    if len(json.dumps(evidence))>15000:
        evidence.pop("ingest_timing",None)
        evidence["timing_omitted_due_to_size"]=True
    return dict(**failure_key(h),observed_monotonic=now,observed_unix=time.time(),
                reason="native_enobufs",lost_samples=None,state="waiting",evidence=evidence)

class Journal:
    def __init__(self,path=PATH,clock=time.monotonic):
        self.path=Path(path) if path is not None else None
        self.clock=clock
        self.data=dict(incidents=0,attempts=0,recovered=0,last_attempt=None,last_boot=None,
                       state="idle",reason=None,accepted_pages=None,lost_samples=None,
                       next_attempt=None,backoff=COOLDOWN,recurrence_streak=0,pending=None,history=[])
        self.usable=True
        if self.path is not None:
            try:
                fd=os.open(self.path,os.O_RDONLY|os.O_NOFOLLOW)
                with os.fdopen(fd,"rb") as f:
                    st=os.fstat(f.fileno())
                    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1:raise ValueError()
                    b=f.read(MAX_JOURNAL_BYTES+1)
                if len(b)>MAX_JOURNAL_BYTES:raise ValueError()
                d=json.loads(b)
                added={"next_attempt","backoff","recurrence_streak","pending","history"}
                if set(d)==set(self.data)-added:
                    # Old completed/blocked identity must never be attempted again.
                    d.update({k:self.data[k] for k in added})
                if (not isinstance(d,dict) or set(d)!=set(self.data) or any(type(d[k]) is not int or d[k]<0 for k in ("incidents","attempts","recovered"))
                    or d["recovered"]>d["attempts"] or d["attempts"]>d["incidents"]
                    or (d["last_attempt"] is not None and (type(d["last_attempt"]) not in (int,float) or not 0<=d["last_attempt"]<=clock()))
                    or (d["last_boot"] is not None and not isinstance(d["last_boot"],str))
                    or type(d["recurrence_streak"]) is not int or not 0<=d["recurrence_streak"]<=16
                    or type(d["backoff"]) is not int or not COOLDOWN<=d["backoff"]<=MAX_BACKOFF
                    or not isinstance(d["history"],list) or len(d["history"])>HISTORY_LIMIT
                    or any(not isinstance(x,dict) for x in d["history"])
                    or d["state"] not in ("idle","waiting","attempting","recovered","blocked","error","cancelled")
                    or (d["state"]=="waiting" and (not isinstance(d["pending"],dict) or
                        set(d["pending"])!={"boot_id","plan_id","epoch","accepted_pages","calibrated","ais_requested"} or
                        d["pending"].get("boot_id")!=d["last_boot"] or
                        type(d["next_attempt"]) not in (int,float) or not 0<=d["next_attempt"]<=clock()+MAX_BACKOFF))
                    or (d["state"]!="waiting" and d["pending"] is not None)):raise ValueError()
                self.data=d
                if d["state"]=="attempting":
                    self.usable=False
                    self.data.update(state="blocked",reason="previous recovery interrupted; manual action required")
            except FileNotFoundError:pass
            except (OSError,ValueError,TypeError):
                self.usable=False;self.data.update(state="blocked",reason="invalid RAM recovery journal")
    def snapshot(self,include_history=True):
        d=copy.deepcopy(self.data if include_history else {k:v for k,v in self.data.items() if k!="history"})
        d["retry_in_seconds"]=None if d["state"]!="waiting" else max(0,math.ceil(d["next_attempt"]-self.clock()))
        return d
    def save(self):
        if self.path is None:return True
        tmp=None
        try:
            st=self.path.parent.lstat()
            if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077:raise OSError("unsafe recovery directory")
            b=json.dumps(self.data,separators=(",",":"),allow_nan=False)
            if len(b)>MAX_JOURNAL_BYTES:raise ValueError("recovery journal too large")
            with tempfile.NamedTemporaryFile(mode="w",dir=self.path.parent,prefix=".recovery-",delete=False) as f:
                tmp=Path(f.name);f.write(b)
            os.replace(tmp,self.path)
            return True
        except (OSError,ValueError):
            self.usable=False;self.data.update(state="blocked",reason="RAM recovery journal unavailable",pending=None,next_attempt=None)
            return False
        finally:
            if tmp is not None:
                try:tmp.unlink(missing_ok=True)
                except OSError:pass
    def _record_state(self,state,reason):
        if self.data["history"]:
            self.data["history"][-1].update(state=state,outcome=str(reason)[:512],updated_monotonic=self.clock())
    def cancel_waiting(self,reason):
        if self.data["state"]=="waiting":self.finish("cancelled",reason)
    def consider(self,h):
        if not self.usable:return False
        now=self.clock();key=failure_key(h)
        if self.data["state"]=="waiting" and key!=self.data["pending"]:
            self.cancel_waiting("receiver failure identity changed")
        if h["boot_id"]!=self.data["last_boot"]:
            last=self.data["last_attempt"]
            # Escalate only if the previous attempt was followed by another
            # failure before its current minimum spacing; cap at one per hour.
            backoff=self.data["backoff"]
            streak=self.data["recurrence_streak"]
            if last is None or now-last>=MAX_BACKOFF:backoff=COOLDOWN;streak=0
            elif now-last<backoff:
                streak=min(16,streak+1)
                if streak>1:backoff=min(MAX_BACKOFF,2*backoff)
            else:streak=0
            due=now if last is None else max(now,last+backoff)
            self.data.update(last_boot=h["boot_id"],incidents=self.data["incidents"]+1,
                             accepted_pages=h["dma_reader_pages_delivered"],lost_samples=None,
                             reason="native_enobufs; retry scheduled",state="waiting",pending=key,
                             next_attempt=due,backoff=backoff,recurrence_streak=streak)
            self.data["history"]=(self.data["history"]+[incident(h,now)])[-HISTORY_LIMIT:]
            if not self.save():return False
        if self.data["state"]!="waiting" or key!=self.data["pending"] or now<self.data["next_attempt"]:return False
        self.data.update(state="attempting",attempts=self.data["attempts"]+1,last_attempt=now,
                         pending=None,next_attempt=None,reason="native_enobufs")
        self._record_state("attempting","native_enobufs")
        return self.save()
    def finish(self,state,reason):
        self.data.update(state=state,reason=str(reason)[:512],pending=None,next_attempt=None)
        self._record_state(state,reason)
        if state=="recovered":self.data["recovered"]+=1
        self.save()
