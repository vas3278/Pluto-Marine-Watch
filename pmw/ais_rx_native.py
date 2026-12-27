"""Opt-in native AIS RX from already accepted PMD1 payloads."""
import ctypes as C
from pathlib import Path

AIS_NATIVE_PATH=Path(__file__).with_name("libpmw_ais_rx.so")
AIS_FREQ=(161975000,162025000)
FRAME=C.CFUNCTYPE(C.c_int,C.c_uint,C.c_void_p,C.c_uint)

class NativeAIS:
    def __init__(self,config,store,path=AIS_NATIVE_PATH):
        self.store=store
        self.error=None
        self.handle=None
        self.routes={i:r["frequency_hz"] for i,r in enumerate(config["routes"])
                     if r["kind"]=="digital" and r["frequency_hz"] in AIS_FREQ}
        if (not self.routes or len(self.routes)>2 or len(set(self.routes.values()))!=len(self.routes)
                or config["sample_rate_hz"]!=50000*config["hop"]):
            raise ValueError("native AIS requires uniquely configured 50k IQ routes")
        self.lib=C.CDLL(str(path))
        self.lib.pmw_ais_abi.argtypes=()
        self.lib.pmw_ais_abi.restype=C.c_uint
        if self.lib.pmw_ais_abi()!=1:raise ValueError("native AIS ABI mismatch")
        self.lib.pmw_ais_new.argtypes=(C.c_char_p,C.c_uint,C.c_uint,C.c_uint)
        self.lib.pmw_ais_new.restype=C.c_void_p
        self.lib.pmw_ais_free.argtypes=(C.c_void_p,)
        self.lib.pmw_ais_feed.argtypes=(C.c_void_p,C.c_char_p,C.c_size_t,FRAME)
        self.lib.pmw_ais_feed.restype=C.c_char_p
        self.lib.pmw_ais_finish.argtypes=(C.c_void_p,)
        self.lib.pmw_ais_finish.restype=C.c_char_p
        ids=list(self.routes)
        mask=bytes(1 if r["kind"]=="digital" else 0 for r in config["routes"])
        self.handle=self.lib.pmw_ais_new(mask,len(mask),ids[0],ids[1] if len(ids)==2 else 0xffffffff)
        if not self.handle:raise ValueError("native AIS initialization refused")
        @FRAME
        def emit(ch,data,bits):
            try:
                self.store.accept(C.string_at(data,(bits+7)//8),bits,self.routes[ch])
                return 0
            except Exception as e:
                self.error=str(e)
                return 1
        self.callback=emit
        self.set_enabled_native=getattr(self.lib,"pmw_ais_set_enabled",None)
        if self.set_enabled_native is not None:
            self.set_enabled_native.argtypes=(C.c_void_p,C.c_uint,C.c_uint)
            self.set_enabled_native.restype=C.c_int
    def can_switch(self,ch):
        return ch not in self.routes or self.set_enabled_native is not None
    def set_enabled(self,ch,enabled):
        if ch not in self.routes or not self.handle:return
        if self.set_enabled_native is None or self.set_enabled_native(self.handle,ch,int(enabled)):
            raise ValueError("native AIS route switch refused")
    def feed(self,page):
        if not self.handle:return
        try:
            self.store.enabled=True
            err=self.lib.pmw_ais_feed(self.handle,page,len(page),self.callback)
            if err:
                raise ValueError(self.error or err.decode("ascii"))
        except (ValueError,OSError) as exc:
            self.error=str(exc)
            self.close()
    def finish(self):
        if self.handle:
            err=self.lib.pmw_ais_finish(self.handle)
            if err:self.error=err.decode("ascii")
        self.close()
    def close(self):
        if self.handle:
            self.lib.pmw_ais_free(self.handle)
            self.handle=None
        self.store.enabled=False
