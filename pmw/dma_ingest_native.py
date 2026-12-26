"""Optional native PMW2 ingest; count-only IQ while digital decoding is absent."""
import ctypes as C


PCM=C.CFUNCTYPE(C.c_int,C.c_uint,C.c_uint64,C.c_void_p,C.c_uint,C.c_uint)
METRIC=C.CFUNCTYPE(C.c_int,C.c_uint,C.c_uint64,C.c_uint64,C.c_uint64,C.c_uint)


def open_library(path):
    lib=C.CDLL(str(path))
    lib.pmw_native_abi.argtypes=()
    lib.pmw_native_abi.restype=C.c_uint
    if lib.pmw_native_abi()!=1:
        raise ValueError("native DMA parser ABI mismatch")
    lib.pmw_native_new.argtypes=(C.c_char_p,C.c_uint,C.c_uint,C.c_uint)
    lib.pmw_native_new.restype=C.c_void_p
    lib.pmw_native_free.argtypes=(C.c_void_p,)
    lib.pmw_native_free.restype=None
    lib.pmw_native_iq.argtypes=(C.c_void_p,)
    lib.pmw_native_iq.restype=C.c_uint64
    lib.pmw_native_feed.argtypes=(C.c_void_p,C.c_char_p,C.c_size_t,PCM,METRIC)
    lib.pmw_native_feed.restype=C.c_char_p
    lib.pmw_native_finish.argtypes=(C.c_void_p,PCM)
    lib.pmw_native_finish.restype=C.c_char_p
    return lib


def consume_native(lib, payloads, config, emit_pcm, emit_iq_count, emit_metric,
                   *, chunk_samples=160, stop_requested=lambda:False, on_page_end=lambda:None,capture=None,ais=None,timing=None):
    """Feed trusted PMD1 payloads, no route changes or recovery on error."""
    mask=bytes(1 if r["kind"]=="digital" else 0 for r in config["routes"])
    handle=lib.pmw_native_new(mask,len(mask),config["hop"],chunk_samples)
    if not handle:
        raise ValueError("could not initialize native DMA parser")
    callback_error=None
    @PCM
    def pcm(ch,index,data,n,active):
        nonlocal callback_error
        try:
            emit_pcm(ch,index,C.string_at(data,n),bool(active))
            return 0
        except BaseException as exc:
            callback_error=exc
            return 1
    @METRIC
    def metric(ch,frame,power,noise,flags):
        nonlocal callback_error
        try:
            emit_metric(ch,frame,power,noise,flags)
            return 0
        except BaseException as exc:
            callback_error=exc
            return 1
    def check(error):
        if callback_error is not None:
            raise callback_error
        if error is not None:
            raise ValueError(error.decode("ascii"))
    def flush_iq():
        n=lib.pmw_native_iq(handle)
        if n:
            emit_iq_count(n)
    def measured(name,fn,*args):
        if timing is None:return fn(*args)
        started=timing.start_stage(force=name in ("capture_finalize","ais_finish","ais_close","native_free"))
        try:return fn(*args)
        finally:timing.finish_stage(name,started)
    feed_stage="native_feed_audio_capture" if capture is not None else "native_feed_audio"
    try:
        if capture is not None:measured("capture_tick",capture.attach,lib,handle,config)
        for page in payloads:
            if stop_requested():
                return False
            check(measured(feed_stage,lib.pmw_native_feed,handle,page,len(page),pcm,metric))
            if ais is not None:measured("ais_feed",ais.feed,page)
            measured("iq_count",flush_iq)
            on_page_end()
            if capture is not None:measured("capture_tick",capture.tick)
            if timing is not None:timing.finish_page()
        if stop_requested():
            return False
        check(measured(feed_stage,lib.pmw_native_finish,handle,pcm))
        if ais is not None:measured("ais_finish",ais.finish)
        return True
    except BaseException as exc:
        if timing is not None:timing.freeze_fault(exc)
        raise
    finally:
        try:
            measured("iq_count",flush_iq)
        finally:
            try:
                if capture is not None:measured("capture_finalize",lambda:capture.tick(finish=True))
            finally:
                try:
                    if ais is not None:measured("ais_close",ais.close)
                finally:measured("native_free",lib.pmw_native_free,handle)
