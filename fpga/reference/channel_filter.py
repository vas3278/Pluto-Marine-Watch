"""Service-specific streaming complex filter, independent of channel routing."""
import numpy as np
from scipy.signal import firwin,lfilter

class ChannelFilter:
    """Experimental NFM profiles; not regulatory masks or digital decoders."""
    def __init__(self,profile="wide",fs=50000):
        if profile not in ("wide","narrow") or fs!=50000:
            raise ValueError("supported profiles require 50 kS/s")
        self.profile=profile
        self.h=np.ones(1) if profile=="wide" else firwin(129,5000,fs=fs,window=("kaiser",8))
        self.zi=np.zeros(len(self.h)-1,complex)
        self.delay_samples=(len(self.h)-1)//2

    def push(self,iq):
        x=np.asarray(iq,dtype=complex)
        if x.ndim!=1 or not np.all(np.isfinite(x)):
            raise ValueError("invalid IQ")
        if not len(x) or self.profile=="wide":
            return x.copy()
        y,self.zi=lfilter(self.h,[1.],x,zi=self.zi)
        return y
