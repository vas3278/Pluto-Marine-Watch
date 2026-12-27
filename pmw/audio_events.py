"""Per-channel PCM pre-roll and PMW1 event assembly.

Single-owner ingest API. Sample indexes are per-channel PCM sample indexes
at 16000 Hz, not raw FPGA ADC indexes. Feed chronologically aligned PCM
and squelch edges; a DMA adapter must perform that alignment.
"""
from collections import deque
from dataclasses import dataclass, field
import uuid

@dataclass
class ChannelState:
    history: deque = field(default_factory=deque)
    history_samples: int = 0
    next_sample: int | None = None
    event_id: str | None = None
    sequence: int = 0
    start_sample: int = 0
    trigger_sample: int = 0
    written_samples: int = 0
    pending: bytearray = field(default_factory=bytearray)
    pending_start: int = 0
    startup_until: int | None = None
    startup_complete: bool = False
    startup_muted_samples: int = 0

class AudioEvents:
    RATE = 16000
    def __init__(self, log, device_id, boot_id, frequencies, preroll_samples=16000,
                 chunk_samples=1600, segment_samples=16000*60, live=None,
                 channel_labels=None, plan_id=None):
        if not 0<=preroll_samples<=self.RATE*5 or not 1<=chunk_samples<=self.RATE:
            raise ValueError("invalid buffering")
        if not chunk_samples<=segment_samples<=self.RATE*600 or preroll_samples>=segment_samples:
            raise ValueError("invalid segment length")
        self.log, self.device_id, self.boot_id = log,device_id,boot_id
        self.frequencies=dict(frequencies)
        self.channel_labels={ch:str(label) for ch,label in (channel_labels or {}).items()
                             if ch in self.frequencies and label is not None}
        self.plan_id=plan_id
        self.states={ch:ChannelState() for ch in self.frequencies}
        self.preroll_samples=preroll_samples
        self.chunk_samples=chunk_samples
        self.segment_samples=segment_samples
        self.live=live
        self.recording_clock_enabled=False
        self.playback_trim_max_samples=0
        # Physical bench only: protect archive/live from transient SQL at a new epoch.
        self.startup_mute_samples=0

    def startup_closed(self,ch):
        return bool(self.startup_mute_samples and not self.states[ch].startup_complete)

    def startup_status(self):
        return dict(duration_ms=self.startup_mute_samples*1000//self.RATE,
                    pending_channels=sum(self.startup_closed(ch) for ch in self.states),
                    muted_pcm_samples=sum(st.startup_muted_samples for st in self.states.values()))

    def _emit(self,ch,kind,index,payload=b"",**extra):
        st=self.states[ch]
        h=dict(protocol_version=1,device_id=self.device_id,boot_id=self.boot_id,
               event_id=st.event_id,sequence=st.sequence,type=kind,
               frequency_hz=self.frequencies[ch],channel=ch,modulation="NFM",
               monotonic_sample_index=index,start_utc=None,clock_synchronized=False)
        if ch in self.channel_labels:
            h["channel_label"]=self.channel_labels[ch]
        if self.plan_id is not None:
            h["plan_id"]=self.plan_id
        h.update(extra)
        self.log.append(h,payload)
        st.sequence+=1

    def _flush(self,ch):
        st=self.states[ch]
        if st.pending:
            self._emit(ch,"AUDIO",st.pending_start,bytes(st.pending),
                       codec="pcm_s16le",sample_rate_hz=self.RATE,channels=1)
            st.pending.clear()

    def _start(self,ch,index,trigger,continued=False):
        st=self.states[ch]
        st.event_id=uuid.uuid4().hex
        st.sequence=0
        st.start_sample=index
        st.trigger_sample=trigger
        st.written_samples=0
        st.pending.clear()
        from .recording_clock import recording_stamp
        stamp=recording_stamp(trigger-index) if self.recording_clock_enabled else {}
        self._emit(ch,"EVENT_START",index,trigger_sample_index=trigger,**stamp,
                   preroll_samples=trigger-index,continued=continued,
                   **({"playback_trim_max_samples":self.playback_trim_max_samples} if self.playback_trim_max_samples else {}))

    def _finish(self,ch,reason,playback_trim_tail_samples=0):
        st=self.states[ch]
        if st.event_id is None:
            return
        self._flush(ch)
        # Trim applies only to a validated SQL noise closure. Never trim raw
        # records, gaps, manual stops or all of an event after segmentation.
        trim=(max(0,min(playback_trim_tail_samples,self.playback_trim_max_samples,7680,st.written_samples-1920))
              if reason=="squelch" else 0)
        self._emit(ch,"EVENT_END",st.start_sample+st.written_samples,
                   end_utc=None,duration_ms=st.written_samples*1000/self.RATE,
                   sample_count=st.written_samples,reason=reason,
                   dropped_samples=None if reason=="gap" else 0,
                   **({"playback_trim_tail_samples":trim} if trim else {}))
        st.event_id=None

    def _record(self,ch,index,pcm):
        st=self.states[ch]
        offset=0
        count=len(pcm)//2
        while offset<count:
            if st.written_samples==self.segment_samples:
                self._finish(ch,"segment_limit")
                self._start(ch,index+offset,index+offset,continued=True)
            take=min(count-offset,self.chunk_samples-len(st.pending)//2,
                     self.segment_samples-st.written_samples)
            if not st.pending:
                st.pending_start=index+offset
            st.pending.extend(pcm[2*offset:2*(offset+take)])
            st.written_samples+=take
            offset+=take
            if len(st.pending)==2*self.chunk_samples:
                self._flush(ch)

    def _remember(self,st,index,pcm):
        if not self.preroll_samples or not pcm:
            return
        st.history.append((index,pcm))
        st.history_samples+=len(pcm)//2
        while st.history_samples>self.preroll_samples:
            idx,data=st.history.popleft()
            excess=st.history_samples-self.preroll_samples
            discard=min(excess,len(data)//2)
            st.history_samples-=discard
            if discard<len(data)//2:
                st.history.appendleft((idx+discard,data[2*discard:]))

    def ingest(self,ch,index,pcm,active,*,publish_live=None,archive_active=None,playback_trim_tail_samples=0):
        """One contiguous PCM block with constant squelch state.

        Edges apply before the first sample in this block. No padding across gaps.
        Optional archive_active is independent of the live carrier decision;
        a future post-detector modulation policy can suppress archive only.
        Callers split blocks at edges; a falling edge can have an empty payload.
        """
        st=self.states[ch]
        pcm=bytes(pcm)
        if type(index) is not int or index<0 or len(pcm)%2 or type(active) is not bool or (archive_active is not None and type(archive_active) is not bool):
            raise ValueError("invalid PCM block")
        if type(playback_trim_tail_samples) is not int or not 0<=playback_trim_tail_samples<=7680 or (playback_trim_tail_samples and active):
            raise ValueError("invalid playback tail marker")
        # Do not place settling noise in *either* live PCM or pre-roll.
        # Bench metrics continue updating their real gate during this interval.
        # Sample ordinals give a deterministic interval regardless of DMA bursts.
        if self.startup_closed(ch):
            if st.startup_until is None:
                # A zero-length squelch edge does not start the sample timer.
                if not pcm:return
                st.startup_until=index+self.startup_mute_samples
            discarded=min(len(pcm)//2,max(0,st.startup_until-index))
            if discarded:
                st.startup_muted_samples+=discarded
                index+=discarded
                pcm=pcm[2*discarded:]
                st.next_sample=index
            if index>=st.startup_until:
                st.startup_complete=True
            if not pcm or not st.startup_complete:
                return
        if self.live is not None:
            publish=self.live.publish if publish_live is None else publish_live
            freq=self.frequencies[ch]
            if len(pcm)<=32000:
                publish(freq,pcm,active)
            else:
                for offset in range(0,len(pcm),32000):
                    publish(freq,pcm[offset:offset+32000],active)
        active=active if archive_active is None else archive_active
        if st.next_sample is not None and index!=st.next_sample:
            if st.event_id is not None:
                self._flush(ch)
                self._emit(ch,"GAP",st.next_sample,next_sample_index=index,
                           missing_samples=max(0,index-st.next_sample))
                self._finish(ch,"gap")
            st.history.clear()
            st.history_samples=0
        if active and st.event_id is None:
            start=st.history[0][0] if st.history else index
            self._start(ch,start,index)
            for prior,data in st.history:
                self._record(ch,prior,data)
        elif not active and st.event_id is not None:
            self._finish(ch,"squelch",playback_trim_tail_samples)
        if active:
            self._record(ch,index,pcm)
        self._remember(st,index,pcm)
        st.next_sample=index+len(pcm)//2

    def reset_route(self,ch):
        """Operator route mask: close confirmed prefix, not an acquisition gap."""
        st=self.states[ch]
        self._finish(ch,"operator_disabled")
        # Discard pre-roll/continuity, but preserve an unfinished physical
        # startup mute interval. A toggle must not defeat the RF settling gate.
        self.states[ch]=ChannelState(startup_complete=st.startup_complete,
                                    startup_until=st.startup_until,
                                    startup_muted_samples=st.startup_muted_samples)

    def clear_archive_state(self):
        """After a successful clear, drop old pending audio and pre-roll.
        The next active PCM starts a fresh event; live fanout stays intact."""
        for st in self.states.values():
            st.event_id=None;st.pending.clear();st.history.clear();st.history_samples=0
            st.written_samples=0;st.sequence=0

    def close(self, fault=False):
        """Close all active events; an acquisition fault has unknown missing tail."""
        for ch,st in self.states.items():
            if fault and st.event_id is not None:
                self._flush(ch)
                self._emit(ch,"GAP",st.next_sample,
                           next_sample_index=None,missing_samples=None,
                           reason="acquisition_fault")
            self._finish(ch,"gap" if fault else "shutdown")
            if fault:
                st.history.clear()
                st.history_samples=0
                st.next_sample=None
            if self.live is not None:
                self.live.publish(self.frequencies[ch],b"",False)
