"""Validate retained PCM events and produce interoperable WAV recordings."""
import io
import wave

def inspect_event(records, include_pcm=False):
    if not records:
        return None,None
    first=records[0][0]
    last=records[-1][0]
    started=first.get("type")=="EVENT_START" and first.get("sequence")==0
    ended=last.get("type")=="EVENT_END"
    expected=first.get("monotonic_sample_index")
    intact=started and type(expected) is int
    count=0
    parts=[]
    gap=False
    for seq,(h,payload) in enumerate(records):
        if h.get("sequence")!=seq or any(h.get(k)!=first.get(k) for k in ("device_id","boot_id","event_id","frequency_hz","channel")):
            intact=False
        kind=h.get("type")
        if kind=="AUDIO":
            if (h.get("codec")!="pcm_s16le" or h.get("sample_rate_hz")!=16000
                or h.get("channels")!=1 or len(payload)%2
                or h.get("monotonic_sample_index")!=expected):
                intact=False
            count+=len(payload)//2
            if type(expected) is int:
                expected+=len(payload)//2
            if include_pcm:
                parts.append(payload)
        elif kind=="GAP":
            gap=True
        elif kind=="EVENT_START" and seq==0:
            pass
        elif kind=="EVENT_END" and seq==len(records)-1:
            if h.get("sample_count")!=count or h.get("monotonic_sample_index")!=expected:
                intact=False
        else:
            intact=False
    status=("incomplete" if not intact else "open" if not ended else "gap" if gap else "complete")
    summary=dict(event_id=first.get("event_id"),frequency_hz=first.get("frequency_hz"),
        channel=first.get("channel"),channel_label=first.get("channel_label"),
        plan_id=first.get("plan_id"),device_id=first.get("device_id"),boot_id=first.get("boot_id"),
        start_utc=first.get("start_utc"),start_sample=first.get("monotonic_sample_index"),
        duration_ms=count/16,status=status,reason=last.get("reason"),
        playable=status in ("complete","gap") and count>0)
    return summary,b"".join(parts) if include_pcm and summary["playable"] else None

def wav_bytes(pcm):
    output=io.BytesIO()
    with wave.open(output,"wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm)
    return output.getvalue()

def event_summaries(log,frequency_hz=None,limit=50):
    result=[]
    for event_id in log.recent_event_ids(frequency_hz,limit):
        records=log.event_records(event_id)
        if records and any(h.get("type") in ("EVENT_START","AUDIO","EVENT_END") for h,_ in records):
            summary,_=inspect_event(records)
            result.append(summary)
    return result
