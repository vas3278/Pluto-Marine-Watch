"""Validate fixed PMD1 pages before exposing their compact PMW2 payload."""
import struct
from .dma_compact import exact

PAGE_BYTES=8192
PAGE_MAGIC=0x0000000131444d50

class DMAPageReader:
    def __init__(self,stream,page_bytes=PAGE_BYTES):
        if page_bytes<32 or page_bytes%8:
            raise ValueError("invalid DMA page size")
        self.stream=stream
        self.page_bytes=page_bytes
        self.sequence=0
        self.pending=b""
        self.offset=0
        self.failed=False

    def _next(self):
        try:
            page=exact(self.stream,self.page_bytes,True)
            if page is None:
                return False
            magic,seq=struct.unpack_from("<QQ",page)
            status=struct.unpack_from("<Q",page,len(page)-8)[0]
            if magic!=PAGE_MAGIC:
                raise ValueError("invalid DMA page magic/version")
            if seq!=self.sequence:
                raise ValueError("DMA page sequence discontinuity")
            if status:
                raise ValueError("DMA page fault or invalid status")
            self.sequence=(self.sequence+1)&((1<<64)-1)
            self.pending=page[16:-8]
            self.offset=0
            return True
        except Exception:
            self.failed=True
            raise

    def payloads(self):
        """Yield validated page payloads without record-sized copies."""
        if self.failed:
            raise ValueError("DMA page reader failed")
        while self.offset!=len(self.pending) or self._next():
            payload=self.pending if self.offset==0 else self.pending[self.offset:]
            self.offset=len(self.pending)
            yield payload

    def read(self,n):
        if self.failed:
            raise ValueError("DMA page reader failed")
        if not 0<=n<=1048576:
            raise ValueError("invalid bounded read")
        out=bytearray()
        while len(out)<n:
            if self.offset==len(self.pending) and not self._next():
                break
            take=min(n-len(out),len(self.pending)-self.offset)
            out.extend(self.pending[self.offset:self.offset+take])
            self.offset+=take
        return bytes(out)
