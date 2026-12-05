"""Streaming, simultaneous physical-frequency routing for the floating-point oracle."""
from numbers import Integral
import numpy as np
from filter_design import FS, TAPS, primary_coefficients

LO=159_025_000
BINS=512
HOP=256
STEP=FS//BINS
SHIFT=STEP//2
OUTPUT_RATE=FS//HOP

class HybridBank:
    """Primary PFB plus sparse DDC; dense grid uses one 1024-bin bank.

    Both banks use the same wide prototype. Narrow service filters are separate.
    Routing is fixed at construction, not time-shared scanning.
    Auto is a reference implementation heuristic, not a synthesized FPGA policy.
    """
    def __init__(self, frequencies, routing="auto", start_index=0):
        if routing not in ("auto","ddc","dual","dense"):
            raise ValueError("invalid routing")
        frequencies=tuple(frequencies)
        if not frequencies or any(isinstance(f,bool) or not isinstance(f,Integral) for f in frequencies):
            raise ValueError("integer physical frequencies required")
        self.frequencies=tuple(dict.fromkeys(map(int,frequencies)))
        offsets=[f-LO for f in self.frequencies]
        if any(abs(f)+15000>=FS/2 for f in offsets):
            raise ValueError("frequency outside capture")
        self.h=primary_coefficients()
        self.k=np.arange(BINS)
        self.n=np.arange(TAPS)
        primary=[(i,f//STEP % BINS) for i,f in enumerate(offsets) if f%STEP==0]
        half=[(i,(f-SHIFT)//STEP % BINS) for i,f in enumerate(offsets) if f%STEP==SHIFT]
        use_dense=routing=="dense" or (routing=="auto" and len(half)>=2)
        dense=[(i,f//SHIFT % (2*BINS)) for i,f in enumerate(offsets) if f%SHIFT==0] if use_dense else []
        primary=[] if use_dense else primary
        shifted=half if routing=="dual" else []
        used={i for i,k in primary+shifted+dense}
        self.primary=primary
        self.shifted=shifted
        self.dense=dense
        self.dense_k=np.arange(2*BINS)
        self.ddc=[(i,f,self.h*np.exp(-2j*np.pi*f*self.n/FS))
                  for i,f in enumerate(offsets) if i not in used]
        self.shift_h=self.h*np.exp(-2j*np.pi*SHIFT*self.n/FS) if shifted else None
        self.routes=tuple("dense" if i in {j for j,k in dense} else
                          "primary" if i in {j for j,k in primary} else
                          "shifted" if i in {j for j,k in shifted} else "ddc"
                          for i in range(len(offsets)))
        self.reset(start_index)

    def reset(self,start_index=0):
        if not isinstance(start_index,Integral) or start_index<0:
            raise ValueError("invalid sample index")
        self.received=self.start=int(start_index)
        self.buffer=np.empty(0,complex)

    @staticmethod
    def phase(f,s):
        return np.exp(-2j*np.pi*((int(f)*int(s))%FS)/FS)

    def push(self,iq,start_index=None):
        if start_index is not None and (not isinstance(start_index,Integral) or start_index!=self.received):
            raise ValueError("IQ discontinuity: expected %d" % self.received)
        x=np.asarray(iq,dtype=complex)
        if x.ndim!=1 or not np.all(np.isfinite(x)):
            raise ValueError("invalid IQ")
        x=np.concatenate((self.buffer,x))
        count=max(0,(len(x)-TAPS)//HOP+1)
        starts=self.start+np.arange(count,dtype=np.int64)*HOP
        y=np.empty((count,len(self.frequencies)),complex)
        for i,s in enumerate(starts):
            w=x[i*HOP:i*HOP+TAPS]
            phase=np.exp(-2j*np.pi*self.k*(int(s)%BINS)/BINS)
            if self.primary:
                p=np.fft.fft((w*self.h).reshape(-1,BINS).sum(axis=0))*phase
                for j,k in self.primary:
                    y[i,j]=p[k]
            if self.shifted:
                p=np.fft.fft((w*self.shift_h).reshape(-1,BINS).sum(axis=0))*phase*self.phase(SHIFT,s)
                for j,k in self.shifted:
                    y[i,j]=p[k]
            if self.dense:
                phase_dense=np.exp(-2j*np.pi*self.dense_k*(int(s)%(2*BINS))/(2*BINS))
                p=np.fft.fft((w*self.h).reshape(-1,2*BINS).sum(axis=0))*phase_dense
                for j,k in self.dense:
                    y[i,j]=p[k]
            for j,f,h in self.ddc:
                y[i,j]=np.dot(w,h)*self.phase(f,s)
        consumed=count*HOP
        self.buffer=x[consumed:].copy()
        self.start+=consumed
        self.received=self.start+len(self.buffer)
        return starts+(TAPS-1)/2,y
