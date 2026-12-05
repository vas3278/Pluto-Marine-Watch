"""Integer reference for a scaled radix-2 PFB; not RTL or a hardware performance claim."""
import numpy as np
from scipy.signal import firwin
from filter_design import FS,TAPS,primary_coefficients,quantize

HOP=256

def round_shift(x,bits):
    if bits==0:
        return x
    half=1<<(bits-1)
    return np.where(x>=0,(x+half)>>bits,-((-x+half)>>bits))

def adc_quantize(x,bits):
    if not isinstance(bits,int) or not 2<=bits<=16:
        raise ValueError("unsupported ADC width")
    x=np.asarray(x,dtype=complex)
    if x.ndim!=1 or not np.all(np.isfinite(x)):
        raise ValueError("invalid IQ")
    scale=(1<<(bits-1))-1
    clipped=int(np.count_nonzero(abs(x.real)>1)+np.count_nonzero(abs(x.imag)>1))
    i=np.rint(np.clip(x.real,-1,1)*scale).astype(np.int64)
    q=np.rint(np.clip(x.imag,-1,1)*scale).astype(np.int64)
    return i,q,clipped

class FixedFFT:
    def __init__(self,bins,data_bits=24,twiddle_bits=18):
        if bins not in (256,512,1024) or not isinstance(data_bits,int) or not isinstance(twiddle_bits,int) or not 16<=data_bits<=30 or not 12<=twiddle_bits<=18:
            raise ValueError("invalid FFT configuration")
        self.bins=bins
        self.data_bits=data_bits
        self.frac=twiddle_bits-2 # Q2 format represents +1 and -1 exactly
        self.k=np.arange(bins,dtype=np.int64)
        n=bins.bit_length()-1
        self.rev=np.zeros(bins,dtype=np.int64)
        for bit in range(n):
            self.rev |= ((self.k>>bit)&1)<<(n-1-bit)
        self.stages=[]
        for bit in range(1,n+1):
            m=1<<bit
            a=-2*np.pi*np.arange(m//2)/m
            self.stages.append((m,*self.twiddle(a)))
        self.rotations={}
        self.saturations=0

    def twiddle(self,a):
        return tuple(np.rint(v*(1<<self.frac)).astype(np.int64) for v in (np.cos(a),np.sin(a)))

    def sat(self,x):
        lo=-(1<<(self.data_bits-1));hi=(1<<(self.data_bits-1))-1
        self.saturations+=int(np.count_nonzero((x<lo)|(x>hi)))
        return np.clip(x,lo,hi)

    def multiply(self,i,q,c,s):
        return round_shift(i*c-q*s,self.frac),round_shift(i*s+q*c,self.frac)

    def transform(self,i,q,start=0):
        i=self.sat(i[self.rev]);q=self.sat(q[self.rev])
        for m,c,s in self.stages:
            a=i.reshape(-1,m);b=q.reshape(-1,m)
            u,v=a[:,:m//2].copy(),b[:,:m//2].copy()
            t,w=self.multiply(a[:,m//2:],b[:,m//2:],c,s)
            a[:,:m//2]=self.sat(round_shift(u+t,1))
            a[:,m//2:]=self.sat(round_shift(u-t,1))
            b[:,:m//2]=self.sat(round_shift(v+w,1))
            b[:,m//2:]=self.sat(round_shift(v-w,1))
        offset=int(start)%self.bins
        if offset not in self.rotations:
            self.rotations[offset]=self.twiddle(-2*np.pi*self.k*offset/self.bins)
        c,s=self.rotations[offset]
        i,q=self.multiply(i,q,c,s)
        return self.sat(i),self.sat(q)

class FixedPFB:
    """Integer ADC, FIR, per-stage scaled FFT and output phase compensation.

    push_integer exposes exact integer I/Q output for RTL vectors.
    push normalizes to complex float for reference comparisons only.
    Caller must not concatenate IQ across a gap; reset creates a new epoch.
    """
    def __init__(self,bins=512,adc_bits=12,coefficient_bits=16,data_bits=24,twiddle_bits=18,start_index=0, *, compact=False):
        self.fft=FixedFFT(bins,data_bits,twiddle_bits)
        if not isinstance(adc_bits,int) or not 2<=adc_bits<=16 or coefficient_bits not in (12,14,16,18):
            raise ValueError("invalid ADC or FIR width")
        self.bins=bins;self.adc_bits=adc_bits
        if compact != (bins == 256):
            raise ValueError('256 bins require compact profile')
        self.hop=128 if compact else HOP
        self.taps=4096 if compact else TAPS
        self.fs=6400000 if compact else FS
        h=firwin(self.taps,10500,fs=self.fs,window=('kaiser',8)) if compact else primary_coefficients()
        self.h,self.gain=quantize(h,coefficient_bits)
        self.adc_scale=(1<<(adc_bits-1))-1
        self.phase_bound=self.adc_scale*int(abs(self.h).reshape(-1,bins).sum(axis=0).max())
        self.phase_shift=max(0,self.phase_bound.bit_length()-(data_bits-2))
        self.scale=bins*(1<<self.phase_shift)/(self.adc_scale*self.gain)
        self.reset(start_index)

    def reset(self,start_index=0):
        if not isinstance(start_index,(int,np.integer)) or start_index<0:
            raise ValueError("invalid sample index")
        self.start=self.received=int(start_index)
        self.bi=np.empty(0,dtype=np.int64);self.bq=np.empty(0,dtype=np.int64)
        self.adc_clipped_components=0;self.fft.saturations=0
        self.fft.rotations.clear()

    def push_integer(self,iq,start_index=None):
        if start_index is not None and start_index!=self.received:
            raise ValueError("IQ discontinuity")
        i,q,clipped=adc_quantize(iq,self.adc_bits)
        self.adc_clipped_components+=clipped
        i=np.r_[self.bi,i];q=np.r_[self.bq,q]
        count=max(0,(len(i)-self.taps)//self.hop+1)
        starts=self.start+np.arange(count,dtype=np.int64)*self.hop
        yi=np.empty((count,self.bins),dtype=np.int64)
        yq=np.empty_like(yi)
        for j,s in enumerate(starts):
            w=slice(j*self.hop,j*self.hop+self.taps)
            a=(i[w]*self.h).reshape(-1,self.bins).sum(axis=0)
            b=(q[w]*self.h).reshape(-1,self.bins).sum(axis=0)
            yi[j],yq[j]=self.fft.transform(round_shift(a,self.phase_shift),round_shift(b,self.phase_shift),s)
        consumed=count*self.hop
        self.bi=i[consumed:].copy();self.bq=q[consumed:].copy()
        self.start+=consumed;self.received=self.start+len(self.bi)
        return starts+(self.taps-1)/2,yi,yq

    def push(self,iq,start_index=None):
        t,i,q=self.push_integer(iq,start_index)
        return t,(i+1j*q)*self.scale
