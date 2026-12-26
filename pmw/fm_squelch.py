"""Continuous FM carrier SQL and independent post-detector modulation features.

The native detector consumes the already available PCM16 stream. No saved RF
floor, no known-quiet interval, no dependence on the FPGA raw SQL state.
The envelope stage is telemetry only; a future classifier may drive the
archive policy separately without muting live reception of weak speech.
"""
import ctypes as C
from pathlib import Path
from .bench_squelch import BenchSquelch

MODE="fm_noise_v1"
LIBRARY=Path(__file__).with_name("libpmw_fm_sql.so")
class Result(C.Structure):
    _fields_=[("noise_power",C.c_float),("voice_power",C.c_float),("envelope_delta",C.c_float),
              ("active",C.c_uint32),("carrier_valid",C.c_uint32),("windows",C.c_uint32),
              ("modulation_valid",C.c_uint32)]
class Edge(C.Structure):
    _fields_=[("offset",C.c_uint32),("active",C.c_uint32)]


def open_library(path):
    lib=C.CDLL(str(Path(path).resolve(strict=True)))
    lib.pmw_sql_abi.restype=C.c_uint32
    lib.pmw_sql_state_size.restype=C.c_uint32
    lib.pmw_sql_feed.argtypes=(C.c_void_p,C.c_char_p,C.c_uint32,C.c_uint32,C.c_uint32,
                               C.POINTER(Edge),C.c_uint32,C.POINTER(Result))
    lib.pmw_sql_feed.restype=C.c_int32
    if lib.pmw_sql_abi()!=1 or not 1<=lib.pmw_sql_state_size()<=4096:
        raise ValueError("incompatible FM SQL companion")
    return lib


class Stream:
    def __init__(self,lib):
        self.lib=lib;self.state=C.create_string_buffer(lib.pmw_sql_state_size())
        self.edges=(Edge*103)();self.result=Result()
        self.next_index=None;self.active=False;self.rf_frame=None;self.rf_valid=False;self.manual=False
        self.snapshot=(False,False,0.,0.,0.,False,0)
    def feed(self,index,payload,rf,level,emit):
        n=len(payload)//2
        if not n:return
        if len(payload)%2 or n>16000 or index<0 or type(index) is not int:
            raise ValueError("invalid PCM for FM SQL")
        if self.next_index is not None and index!=self.next_index:
            # Never carry an old carrier or filter across a gap/epoch.
            C.memset(self.state,0,len(self.state));self.active=False;rf=False
        previous=self.active
        count=self.lib.pmw_sql_feed(self.state,payload,n,rf,level,self.edges,len(self.edges),C.byref(self.result))
        if not 0<=count<=len(self.edges):raise ValueError("FM SQL native feed failed")
        start=0
        for i in range(count):
            at,new=self.edges[i].offset,bool(self.edges[i].active)
            if not start<=at<=n:raise ValueError("invalid FM SQL edge")
            if at>start:emit(index+start,payload[2*start:2*at],previous)
            previous=new;start=at
        if start<n:emit(index+start,payload[2*start:],previous)
        elif count and not previous:
            # Final falling edge closes the event at the exact sample watermark.
            emit(index+n,b"",False)
        self.active=bool(self.result.active);self.next_index=index+n
        r=self.result
        self.snapshot=(self.active,bool(r.carrier_valid),float(r.noise_power),
                       float(r.voice_power),float(r.envelope_delta),bool(r.modulation_valid),int(r.windows))


class FMSquelch(BenchSquelch):
    """Reuse only the established atomic global/override level persistence."""
    mode=MODE
    def __init__(self,config,persistence=None,library=LIBRARY,archive_policy=None):
        super().__init__(config,{"plan_id":config["plan_id"],"quiet_power_sum":{}},persistence)
        lib=open_library(library)
        self.streams={ch:Stream(lib) for ch in self.voice.values()}
        # Optional causal post-detector extension. No classifier enabled in v1.
        self.archive_policy=archive_policy

    def settings(self,change=None):
        data=super().settings(change)
        data["mode"]=MODE
        for row in data["voice"].values():
            row.update(ready=True,calibrated=False,qualified=True,fail_open=False)
        return data

    def health_summary(self):
        level,overrides=self._settings
        return dict(enabled=True,mode=MODE,global_level=level,note=self.settings_note,
                    routes=len(self.streams),open_routes=sum(s.snapshot[0] for s in self.streams.values()),
                    carrier_open=sum(s.snapshot[0] and not s.manual for s in self.streams.values()),
                    manual_routes=sum(s.manual for s in self.streams.values()),
                    valid_routes=sum(s.snapshot[1] for s in self.streams.values()),
                    overrides=len(overrides),calibration_required=False,
                    envelope_policy="telemetry_only")

    def metric(self,ch,frame,power,flags):
        st=self.streams.get(ch)
        if st is None:return None
        st.rf_frame=(8*(frame//self.hop)+24)//25
        st.rf_valid=bool(flags&16 and not flags&8 and power>0)
        return st.snapshot[0]

    def pcm(self,ch,index,payload,raw_active,emit):
        s=self.streams.get(ch)
        if s is None:raise ValueError("PCM on non-voice FM SQL route")
        if type(index) is not int or index<0 or len(payload)%2:
            raise ValueError("malformed FM SQL PCM")
        if not payload:return
        default,overrides=self._settings
        level=overrides.get(ch,default)
        if level==0:
            # Explicit override: no DSP/FFI work while manually open. It is
            # not evidence of a carrier; return diagnostic validity unknown.
            if not s.manual:
                C.memset(s.state,0,len(s.state));s.manual=True
                s.snapshot=(True,False,0.,0.,0.,False,0)
            s.active=True;s.next_index=index+len(payload)//2
            emit(ch,index,payload,True)
            return
        if s.manual:
            s.manual=False;s.active=False;s.next_index=None
        # Native metric watermark may lead the PCM; do not use FPGA active
        # or its frozen estimate. A missing/stale/invalid metric cannot open SQL.
        rf=bool(s.rf_valid and s.rf_frame is not None and -3200<=s.rf_frame-index<=3200)
        if self.archive_policy is None:
            s.feed(index,payload,rf,level,lambda at,data,active:emit(ch,at,data,active))
        else:
            features=s.snapshot  # previous completed observation, no look-ahead
            def output(at,data,active):
                # Policy may only suppress archive, never open it without carrier.
                # Explicit SQL 0 bypasses the policy.
                record=active and bool(self.archive_policy(ch,features))
                emit(ch,at,data,active,archive_active=record)
            s.feed(index,payload,rf,level,output)

    def enrich_metric(self,ch):
        import math
        s=self.streams[ch];active,valid,noise,voice,delta,mod,windows=s.snapshot
        level,overrides=self._settings;n=overrides.get(ch,level)
        def db(p):return round(10*math.log10(max(p,1e-14)),1)
        return dict(bench_sql_level=n,bench_sql_state="manual_open" if n==0 else MODE,
                    effective_rx_active=active,
                    fm_noise_dbfs=db(noise) if windows and valid else None,
                    modulation_dbfs=db(voice) if mod else None,
                    modulation_envelope_delta=round(delta,5) if mod else None,
                    carrier_metric_valid=valid,modulation_metric_valid=mod)
