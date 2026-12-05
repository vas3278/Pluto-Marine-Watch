"""Debug DMA record reader and per-channel PCM/metric alignment.

Not a Linux DMA driver. Hardware fault status must be checked by the driver.
PCM epoch is anchored to the first PFB frame; discontinuities fail closed.
"""
import struct
from .plan_builder import route_kind
from collections import deque
from dataclasses import dataclass, field

RECORD=struct.Struct("<QQQQ")
MAGIC=0x31574d50

def signed(value,width):
    value &= (1<<width)-1
    return value-(1<<width) if value & (1<<(width-1)) else value

def decode_record(raw):
    header,frame,a,b=RECORD.unpack(raw)
    if header>>32!=MAGIC or (header>>24)&255!=1:
        raise ValueError("invalid DMA magic/version")
    kind=(header>>16)&255
    ch=(header>>8)&255
    flags=header&255
    if ch>=128:
        raise ValueError("invalid channel")
    if kind==1 and not flags and a<65536 and b==0:
        return kind,ch,frame,signed(a,16),0,flags
    if kind==2 and not flags and a<(1<<48) and b==0:
        return kind,ch,frame,signed(a,24),signed(a>>24,24),flags
    if kind==3 and flags<32 and a<(1<<58) and b<(1<<58):
        if not flags&16 and (a or b):
            raise ValueError("invalid metric payload")
        return kind,ch,frame,a,b,flags
    raise ValueError("invalid DMA record")

def records(stream):
    while True:
        raw=bytearray()
        while len(raw)<RECORD.size:
            chunk=stream.read(RECORD.size-len(raw))
            if not chunk:
                if raw:
                    raise ValueError("truncated DMA record")
                return
            raw.extend(chunk)
        yield decode_record(raw)

@dataclass
class VoiceState:
    pending: deque=field(default_factory=deque)
    edges: deque=field(default_factory=deque)
    next_index: int=0
    last_metric: int=-1
    active: bool=False
    block: bytearray=field(default_factory=bytearray)
    block_start: int=0

class DMAAdapter:
    def __init__(self,config,emit_pcm,emit_iq=None,emit_metric=None,chunk_samples=160):
        self.hop=config["hop"]
        self.routes=config["routes"]
        self.states={i:VoiceState() for i,c in enumerate(self.routes) if route_kind(c["mode"])=="voice"}
        self.emit_pcm=emit_pcm
        self.emit_iq=emit_iq
        self.emit_metric=emit_metric
        self.chunk_samples=chunk_samples
        if not 1<=chunk_samples<=1600:
            raise ValueError("invalid PCM chunk")
        self.last_iq={}
        self.last_digital_metric={}
    def flush(self,ch,st):
        if st.block:
            self.emit_pcm(ch,st.block_start,bytes(st.block),st.active)
            st.block.clear()
    def drain(self,ch,st,final=False):
        while st.pending and (final or st.pending[0][0]<=st.last_metric):
            frame,index,pcm=st.pending.popleft()
            while st.edges and st.edges[0][0]<=frame:
                _,active=st.edges.popleft()
                if active!=st.active:
                    self.flush(ch,st)
                    st.active=active
            if not st.block:
                st.block_start=index
            st.block.extend(struct.pack("<h",pcm))
            if len(st.block)>=2*self.chunk_samples:
                self.flush(ch,st)
    def accept(self,record):
        kind,ch,frame,a,b,flags=record
        if ch>=len(self.routes) or frame%self.hop:
            raise ValueError("invalid DMA route/frame")
        if kind==2:
            if ch in self.states:
                raise ValueError("voice channel on digital stream")
            if frame!=self.last_iq.get(ch,-self.hop)+self.hop:
                raise ValueError("digital IQ discontinuity")
            self.last_iq[ch]=frame
            if self.emit_iq:
                self.emit_iq(ch,frame,a,b)
            return
        if ch not in self.states:
            if kind!=3:
                raise ValueError("digital channel on voice stream")
            previous=self.last_digital_metric.get(ch,-self.hop)
            if flags&8 or not flags&16 or frame!=previous+500*self.hop:
                raise ValueError("digital metric discontinuity")
            self.last_digital_metric[ch]=frame
            if self.emit_metric:
                self.emit_metric(ch,frame,a,b,flags)
            return
        st=self.states[ch]
        if kind==1:
            # Scheduler emits on input ticks floor(index * 25/8).
            expected=((st.next_index*25)//8)*self.hop
            if frame!=expected:
                raise ValueError("PCM discontinuity")
            st.pending.append((frame,st.next_index,a))
            st.next_index+=1
            if len(st.pending)>512:
                raise ValueError("metric watermark stalled")
        elif kind==3:
            if flags&8 or frame<=st.last_metric:
                raise ValueError("metric discontinuity")
            if not flags&16:
                raise ValueError("metric without power watermark")
            if frame!=(st.last_metric+self.hop*500 if st.last_metric>=0 else self.hop*499):
                raise ValueError("missing metric block")
            st.last_metric=frame
            st.edges.append((frame,bool(flags&1)))
            if len(st.edges)>512:
                raise ValueError("PCM stream stalled")
            if self.emit_metric:
                self.emit_metric(ch,frame,a,b,flags)
        else:
            raise ValueError("unknown DMA record")
        self.drain(ch,st)
    def finish(self):
        for ch,st in self.states.items():
            # Tail beyond last confirmed metric may have unknown squelch state.
            # Do not silently claim it was received under the last known state.
            self.flush(ch,st)
            if st.pending:
                raise ValueError("unconfirmed PCM tail")
