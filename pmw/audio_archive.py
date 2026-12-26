"""Validate retained PCM events and produce interoperable WAV recordings."""
import io
import wave
import struct
from .recording_clock import recorded_fields

def presentation_markers(first):
    """Only trust a self-consistent recorded SQL onset/pre-roll marker."""
    maximum=first.get("playback_trim_max_samples")
    trim=dict(playback_trim_max_samples=maximum) if type(maximum) is int and 0<maximum<=7680 else {}
    start=first.get("monotonic_sample_index")
    trigger=first.get("trigger_sample_index")
    pre=first.get("preroll_samples")
    if (type(start) is int and type(trigger) is int and type(pre) is int
            and 0<=start<=trigger and trigger-start==pre and 0<=pre<=80000):
        return dict(start_sample=start,trigger_sample_index=trigger,preroll_samples=pre,continued=first.get("continued") is True,**trim)
    return dict(start_sample=start,trigger_sample_index=None,preroll_samples=None,continued=None)

def presentation_tail(first,last,count,status):
    maximum=presentation_markers(first).get("playback_trim_max_samples",0)
    trim=last.get("playback_trim_tail_samples",0) if last else 0
    if (status=="complete" and last is not None and last.get("type")=="EVENT_END" and last.get("reason")=="squelch"
            and type(trim) is int and 0<trim<=maximum and trim<=count-1920):
        return dict(playback_trim_tail_samples=trim)
    return {}

def presentation_pcm(pcm,summary):
    """Listening copy only. Keep 120 ms onset guard; never alter saved PCM."""
    pre=summary.get("preroll_samples")
    if type(pre) is not int or pre<0 or pre>80000:return pcm
    skip=max(0,pre-1920)
    if skip>=len(pcm)//2:return pcm
    trim=summary.get("playback_trim_tail_samples",0)
    maximum=summary.get("playback_trim_max_samples",0)
    if (summary.get("status")!="complete" or summary.get("reason")!="squelch"
            or type(trim) is not int or type(maximum) is not int or not 0<=trim<=maximum<=7680
            or skip+trim>=len(pcm)//2):trim=0
    out=bytearray(pcm[skip*2:len(pcm)-trim*2])
    n=len(out)//2;fade=min(128,n//2)
    if fade:
        for i in range(fade):
            if not summary.get("continued"):
                v=struct.unpack_from("<h",out,i*2)[0]
                struct.pack_into("<h",out,i*2,round(v*i/fade))
        if summary.get("reason")=="squelch" and summary.get("status")=="complete":
            for i in range(fade):
                at=n-1-i;v=struct.unpack_from("<h",out,at*2)[0]
                struct.pack_into("<h",out,at*2,round(v*i/fade))
    return bytes(out)

class EventInspector:
    """Incremental state for the same strict archive integrity checks."""

    def __init__(self):
        self.first=self.last=None
        self.sequence=self.count=0
        self.expected=None
        self.intact=True
        self.gap=False

    def feed(self,h,payload):
        first=self.first
        if first is None:
            self.first=first=h
            self.expected=h.get("monotonic_sample_index")
            self.intact=h.get("type")=="EVENT_START" and h.get("sequence")==0 and type(self.expected) is int
        elif self.last.get("type")=="EVENT_END":
            self.intact=False
        if h.get("sequence")!=self.sequence or any(h.get(k)!=first.get(k) for k in ("device_id","boot_id","event_id","frequency_hz","channel")):
            self.intact=False
        kind=h.get("type")
        if kind=="AUDIO":
            if (h.get("codec")!="pcm_s16le" or h.get("sample_rate_hz")!=16000
                or h.get("channels")!=1 or len(payload)%2
                or h.get("monotonic_sample_index")!=self.expected):
                self.intact=False
            n=len(payload)//2
            self.count+=n
            if type(self.expected) is int:
                self.expected+=n
        elif kind=="GAP":
            self.gap=True
        elif kind=="EVENT_START" and self.sequence==0:
            pass
        elif kind=="EVENT_END":
            if h.get("sample_count")!=self.count or h.get("monotonic_sample_index")!=self.expected:
                self.intact=False
        else:
            self.intact=False
        self.last=h
        self.sequence+=1

    def summary(self):
        first,last=self.first,self.last
        if first is None:
            return None
        ended=last.get("type")=="EVENT_END"
        status=("incomplete" if not self.intact else "open" if not ended else "gap" if self.gap else "complete")
        return dict(event_id=first.get("event_id"),frequency_hz=first.get("frequency_hz"),
            channel=first.get("channel"),channel_label=first.get("channel_label"),
            plan_id=first.get("plan_id"),device_id=first.get("device_id"),boot_id=first.get("boot_id"),
            start_utc=first.get("start_utc"),clock_synchronized=first.get("clock_synchronized") is True,**recorded_fields(first),**presentation_markers(first),
            duration_ms=self.count/16,status=status,reason=last.get("reason"),**presentation_tail(first,last,self.count,status),
            playable=status in ("complete","gap") and self.count>0)


def inspect_event(records, include_pcm=False,guard=None):
    state=EventInspector()
    parts=[]
    for j,(h,payload) in enumerate(records):
        if guard is not None and j%16==0:guard()
        state.feed(h,payload)
        if include_pcm and h.get("type")=="AUDIO":
            parts.append(payload)
    summary=state.summary()
    return summary,b"".join(parts) if include_pcm and summary and summary["playable"] else None


def wav_bytes(pcm):
    output=io.BytesIO()
    with wave.open(output,"wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm)
    return output.getvalue()

def event_summaries(log,frequency_hz=None,limit=50,guard=None):
    result=[]
    for event_id in log.recent_event_ids(frequency_hz,limit):
        if guard is not None:guard()
        records=log.event_records(event_id,guard=guard) if guard is not None else log.event_records(event_id)
        if records and any(h.get("type") in ("EVENT_START","AUDIO","EVENT_END") for h,_ in records):
            summary,_=inspect_event(records,guard=guard)
            result.append(summary)
    return result
