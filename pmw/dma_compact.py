"""Compact DMA v2 reference decoder; fixed 16-byte header, padded to 8 bytes."""
import struct
from .dma_adapter import signed
HEADER=struct.Struct("<IBBBBQ")
MAGIC=0x32574d50

def exact(stream,n,eof=False):
    first=stream.read(n)
    if first is not None and len(first)==n:
        return first if type(first) is bytes else bytes(first)
    if not first:
        if eof:return None
        raise ValueError("truncated compact DMA")
    data=bytearray(first)
    while len(data)<n:
        chunk=stream.read(n-len(data))
        if not chunk:
            raise ValueError("truncated compact DMA")
        data.extend(chunk)
    return bytes(data)

def compact_records(stream,hop):
    while True:
        raw=exact(stream,16,True)
        if raw is None:return
        magic,kind,ch,count,flags,start=HEADER.unpack(raw)
        if magic!=MAGIC or ch>=128:
            raise ValueError("invalid compact header")
        if kind==1 and count==32 and flags==0:
            pcm=exact(stream,64)
            for k,(sample,) in enumerate(struct.iter_unpack("<h",pcm)):
                yield 1,ch,((start+k)*25)//8*hop,sample,0,0
        elif kind==2 and count==32 and flags==0:
            iq=exact(stream,192)
            for k in range(32):
                off=6*k
                i=int.from_bytes(iq[off:off+3],"little",signed=True)
                q=int.from_bytes(iq[off+3:off+6],"little",signed=True)
                yield 2,ch,(start+k)*hop,i,q,0
        elif kind==3 and count==1 and flags<32:
            a,b=struct.unpack("<QQ",exact(stream,16))
            if a>=1<<58 or b>=1<<58 or (not flags&16 and (a or b)):
                raise ValueError("invalid metric")
            yield 3,ch,start,a,b,flags
        else:
            raise ValueError("invalid compact record")
