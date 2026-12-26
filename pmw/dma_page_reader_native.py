"""One POSIX DMA producer, bounded pages, and a single Python consumer."""
import ctypes as C
import errno
import os
from pathlib import Path
import time
from threading import Lock

from .dma_pages import PAGE_BYTES

NATIVE_READER_PATH = Path(__file__).with_name("libpmw_dma_page_reader.so")
STAT_NAMES = ("pages_read","pages_delivered","queued","high_water",
              "max_read_gap_ns","sticky_errno","short_bytes","max_idle_ns","max_read_duration_ns")


def open_reader_library(path):
    lib = C.CDLL(str(path), use_errno=True)
    lib.pmw_page_reader_abi.argtypes = ()
    lib.pmw_page_reader_abi.restype = C.c_uint
    if lib.pmw_page_reader_abi() != 2:
        raise ValueError("native DMA page reader ABI mismatch")
    lib.pmw_page_reader_start.argtypes = (C.c_int,C.c_uint)
    lib.pmw_page_reader_start.restype = C.c_void_p
    lib.pmw_page_reader_get.argtypes = (C.c_void_p,C.c_void_p,C.c_uint)
    lib.pmw_page_reader_get.restype = C.c_int
    lib.pmw_page_reader_stats.argtypes = (C.c_void_p,C.POINTER(C.c_uint64))
    lib.pmw_page_reader_stats.restype = None
    lib.pmw_page_reader_stop_stats.argtypes = (C.c_void_p,C.POINTER(C.c_uint64))
    lib.pmw_page_reader_stop_stats.restype = C.c_int
    return lib


class NativeDMAReadError(OSError):
    """Only emitted by a failed native get(); do not infer from error text."""
    def __init__(self,error,pages):
        self.pages=pages
        super().__init__(error,f"native DMA reader after {pages} pages: {os.strerror(error)}")


class NativePageStream:
    """Expose indivisible read(8192); DMAPageReader still validates all pages."""

    SLOTS = 512
    POLL_MS = 25
    STOP_SECONDS = 2.5

    def __init__(self, library, source, stop_requested, publish):
        self.lib = library
        self.stop_requested = stop_requested
        self.publish = publish
        self.buf = C.create_string_buffer(PAGE_BYTES)
        self.stat = (C.c_uint64 * len(STAT_NAMES))()
        self.n = 0
        self.before_wait = None  # optional ingest-owned bounded archive deadline
        self._handle_lock=Lock()
        self.handle = library.pmw_page_reader_start(source.fileno(), self.SLOTS)
        if not self.handle:
            error = C.get_errno() or errno.EIO
            raise OSError(error, "native DMA reader start: "+os.strerror(error))
        self._emit_stats()

    def _emit_stats(self):
        self.lib.pmw_page_reader_stats(self.handle,self.stat)
        self.publish_stats()

    def publish_stats(self):
        self.publish(dict(dma_reader_backend="native",
                     **{"dma_reader_"+name:int(value) for name,value in zip(STAT_NAMES,self.stat)}))

    def sample_stats(self):
        """Fresh producer state for receiver-priority HTTP, even if ingest is delayed."""
        values=(C.c_uint64 * len(STAT_NAMES))()
        with self._handle_lock:
            if not self.handle:
                return None
            self.lib.pmw_page_reader_stats(self.handle,values)
        return dict(dma_reader_backend="native",
                    **{"dma_reader_"+name:int(value) for name,value in zip(STAT_NAMES,values)})

    def read(self, n):
        if n != PAGE_BYTES:
            raise ValueError("native DMA reader accepts full-page reads only")
        while not self.stop_requested():
            timeout=self.POLL_MS
            if self.before_wait is not None:
                timeout=self.before_wait(timeout)
            rc = self.lib.pmw_page_reader_get(self.handle,self.buf,timeout)
            if rc == 1:
                self.n += 1
                if self.n % 16 == 0:
                    self._emit_stats()
                return self.buf.raw
            self._emit_stats()
            if rc == -errno.EAGAIN and self.stat[5] == 0:
                continue
            if rc == 0:
                return b""
            error = -rc if rc < 0 else errno.EIO
            raise NativeDMAReadError(error,self.n)
        return b""

    def close(self):
        if not self.handle:
            return
        self._emit_stats()
        deadline = time.monotonic()+self.STOP_SECONDS
        while True:
            with self._handle_lock:
                result = self.lib.pmw_page_reader_stop_stats(self.handle,self.stat)
                if result == 0:
                    self.handle = None
            if result == 0:
                self.publish_stats()
                return
            error = -result if result < 0 else errno.EIO
            if error not in (errno.ETIMEDOUT,errno.EAGAIN) or time.monotonic() >= deadline:
                raise OSError(error, "native DMA reader did not stop safely: "+os.strerror(error))
