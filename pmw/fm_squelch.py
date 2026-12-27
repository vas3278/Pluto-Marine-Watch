"""Continuous FM carrier SQL and independent post-detector modulation features.

The native detector consumes the already available PCM16 stream. No saved RF
floor, no known-quiet interval, no dependence on the FPGA raw SQL state.
The envelope stage is telemetry only; a future classifier may drive the
archive policy separately without muting live reception of weak speech.
"""
import ctypes as C
from collections import deque
from pathlib import Path

MODE="fm_auto_v2"
LIBRARY=Path(__file__).with_name("libpmw_fm_sql.so")
class Result(C.Structure):
    _fields_=[("noise_power",C.c_float),("voice_power",C.c_float),("envelope_delta",C.c_float),("noise_fraction",C.c_float),
              ("active",C.c_uint32),("carrier_valid",C.c_uint32),("windows",C.c_uint32),
              ("modulation_valid",C.c_uint32)]
class Edge(C.Structure):
    _fields_=[("offset",C.c_uint32),("active",C.c_uint32),("tail_trim",C.c_uint32),("close_reason",C.c_uint32)]


def open_library(path):
    lib=C.CDLL(str(Path(path).resolve(strict=True)))
    lib.pmw_sql_abi.restype=C.c_uint32
    lib.pmw_sql_state_size.restype=C.c_uint32
    lib.pmw_sql_feed.argtypes=(C.c_void_p,C.c_char_p,C.c_uint32,C.c_uint32,
                               C.POINTER(Edge),C.c_uint32,C.POINTER(Result))
    lib.pmw_sql_feed.restype=C.c_int32
    if lib.pmw_sql_abi()!=3 or not 1<=lib.pmw_sql_state_size()<=4096:
        raise ValueError("incompatible FM SQL companion")
    return lib


class Stream:
    def __init__(self,lib):
        self.lib=lib;self.state=C.create_string_buffer(lib.pmw_sql_state_size())
        self.edges=(Edge*103)();self.result=Result()
        self.next_index=None;self.active=False;self.rf_frame=None;self.rf_valid=False
        self.rf_runs=deque(maxlen=32)
        self.opens=self.close_noise=self.close_invalid=self.close_gap=0
        self.last_close_reason=None
        self.snapshot=(False,False,0.,0.,0.,False,0,1.)
    def remember_rf(self,end,valid):
        # Validated native metric covers exactly the preceding 160 PCM samples.
        # Merge unchanged runs; retain the exact invalid windows, even when
        # four consecutive observation windows arrive in one PCM callback.
        runs=self.rf_runs;start=end-160
        if runs and runs[-1][1]==start and runs[-1][2]==valid:
            runs[-1]=(runs[-1][0],end,valid)
        else:runs.append((start,end,valid))

    def feed_confirmed(self,index,payload,emit,close_noise=None):
        stop=index+len(payload)//2;at=index;runs=self.rf_runs
        while at<stop:
            while runs and runs[0][1]<=at:runs.popleft()
            if runs and runs[0][0]<=at:
                _,end,valid=runs[0];end=min(stop,end)
            else:
                # No metric for this portion: never assume valid RF.
                end=min(stop,runs[0][0]) if runs else stop;valid=False
            self.feed(at,payload if at==index and end==stop else payload[2*(at-index):2*(end-index)],valid,emit,close_noise)
            at=end

    def feed(self,index,payload,rf,emit,close_noise=None):
        n=len(payload)//2
        if not n:return
        if len(payload)%2 or n>16000 or index<0 or type(index) is not int:
            raise ValueError("invalid PCM for FM SQL")
        if self.next_index is not None and index!=self.next_index:
            # Never carry an old carrier or filter across a gap/epoch.
            if self.active:self.close_gap+=1;self.last_close_reason="gap"
            C.memset(self.state,0,len(self.state));self.active=False;rf=False
        previous=self.active
        count=self.lib.pmw_sql_feed(self.state,payload,n,rf,self.edges,len(self.edges),C.byref(self.result))
        if not 0<=count<=len(self.edges):raise ValueError("FM SQL native feed failed")
        start=0;marked_close=False
        for i in range(count):
            at,new=self.edges[i].offset,bool(self.edges[i].active)
            if not start<=at<=n:raise ValueError("invalid FM SQL edge")
            if at>start:emit(index+start,payload[2*start:2*at],previous)
            marked_close=False
            why=int(self.edges[i].close_reason)
            if new:self.opens+=1
            elif why==1:self.close_noise+=1;self.last_close_reason="noise"
            elif why==2:self.close_invalid+=1;self.last_close_reason="invalid"
            else:raise ValueError("missing SQL close reason")
            trim=int(self.edges[i].tail_trim)
            if trim:
                if new or not previous or not 0<trim<=7680:raise ValueError("invalid SQL close marker")
                if close_noise is not None:
                    close_noise(index+at,trim);marked_close=True
            previous=new;start=at
        if start<n:emit(index+start,payload[2*start:],previous)
        elif count and not previous and not marked_close:
            # Final falling edge closes the event at the exact sample watermark.
            emit(index+n,b"",False)
        self.active=bool(self.result.active);self.next_index=index+n
        r=self.result
        self.snapshot=(self.active,bool(r.carrier_valid),float(r.noise_power),
                       float(r.voice_power),float(r.envelope_delta),bool(r.modulation_valid),int(r.windows),float(r.noise_fraction))


class FMSquelch:
    """No saved levels or floors; manual live monitor is separate from archive."""
    mode=MODE
    def __init__(self,config,persistence=None,library=LIBRARY,archive_policy=None):
        # persistence argument accepted only for compatibility with callers;
        # never open or write old settings, including an old SQL0 override.
        self.hop=config["hop"]
        self.voice={r["frequency_hz"]:ch for ch,r in enumerate(config["routes"]) if r["kind"]=="voice"}
        self.labels={r["frequency_hz"]:str(r["channel"]) for r in config["routes"] if r["kind"]=="voice"}
        lib=open_library(library)
        self.streams={ch:Stream(lib) for ch in self.voice.values()}
        self.archive_policy=archive_policy
        self.native_batch_samples=160

    def reset_route(self,ch):
        s=self.streams[ch]
        fresh=Stream(s.lib)
        fresh.opens,fresh.close_noise,fresh.close_invalid,fresh.close_gap=s.opens,s.close_noise,s.close_invalid,s.close_gap
        self.streams[ch]=fresh

    def settings(self,change=None):
        if change is not None:
            raise ValueError("automatic FM gate has no adjustable levels; use manual live monitor")
        return dict(enabled=True,mode=MODE,automatic=True,voice={str(f):dict(ready=True) for f in self.voice})

    def health_summary(self):
        return dict(enabled=True,mode=MODE,automatic=True,
                    routes=len(self.streams),open_routes=sum(s.snapshot[0] for s in self.streams.values()),
                    valid_routes=sum(s.snapshot[1] for s in self.streams.values()),
                    calibration_required=False,envelope_policy="telemetry_only",pcm_batch_samples=self.native_batch_samples,
                    native_abi=3,release_ms=600,tail_trim_max_ms=480,
                    open_channels=[dict(frequency_hz=f,channel=self.labels[f]) for f,ch in self.voice.items() if self.streams[ch].snapshot[0]],
                    closes_noise=sum(s.close_noise for s in self.streams.values()),
                    closes_invalid=sum(s.close_invalid for s in self.streams.values()),
                    closes_gap=sum(s.close_gap for s in self.streams.values()))

    def metric(self,ch,frame,power,flags):
        st=self.streams.get(ch)
        if st is None:return None
        st.rf_frame=(8*(frame//self.hop)+24)//25
        st.rf_valid=bool(flags&16 and not flags&8 and power>0)
        if self.native_batch_samples>160:st.remember_rf(st.rf_frame,st.rf_valid)
        return st.snapshot[0]

    def pcm(self,ch,index,payload,raw_active,emit):
        s=self.streams.get(ch)
        if s is None:raise ValueError("PCM on non-voice FM SQL route")
        if type(index) is not int or index<0 or len(payload)%2:
            raise ValueError("malformed FM SQL PCM")
        if not payload:return
        # Native metric watermark may lead the PCM; do not use FPGA active
        # or its frozen estimate. A missing/stale/invalid metric cannot open SQL.
        rf=bool(s.rf_valid and s.rf_frame is not None and -3200<=s.rf_frame-index<=3200)
        if self.archive_policy is None:
            output=lambda at,data,active:emit(ch,at,data,active)
            close=lambda at,trim:emit(ch,at,b"",False,playback_trim_tail_samples=trim)
            if self.native_batch_samples>160:s.feed_confirmed(index,payload,output,close)
            else:s.feed(index,payload,rf,output,close)
        else:
            features=s.snapshot  # previous completed observation, no look-ahead
            def output(at,data,active):
                # Policy may only suppress archive, never open it without carrier.
                record=active and bool(self.archive_policy(ch,features))
                emit(ch,at,data,active,archive_active=record)
            if self.native_batch_samples>160:s.feed_confirmed(index,payload,output)
            else:s.feed(index,payload,rf,output)

    def enrich_metric(self,ch):
        import math
        s=self.streams[ch];active,valid,noise,voice,delta,mod,windows,fraction=s.snapshot
        def db(p):return round(10*math.log10(max(p,1e-14)),1)
        return dict(bench_sql_state=MODE,noise_fraction=round(fraction,5) if windows and valid else None,
                    effective_rx_active=active,
                    fm_noise_dbfs=db(noise) if windows and valid else None,
                    modulation_dbfs=db(voice) if mod else None,
                    modulation_envelope_delta=round(delta,5) if mod else None,
                    carrier_metric_valid=valid,modulation_metric_valid=mod,
                    sql_opens=s.opens,sql_closes_noise=s.close_noise,sql_closes_invalid=s.close_invalid,
                    sql_closes_gap=s.close_gap,sql_last_close_reason=s.last_close_reason)
