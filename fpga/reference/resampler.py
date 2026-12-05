"""Streaming rational audio resampler, 50 kHz to 16 kHz, causal."""
import numpy as np
from scipy.signal import firwin

class AudioResampler:
    up=8
    down=25
    input_rate=50000
    output_rate=16000
    delay_input_samples=32

    def __init__(self):
        self.h=firwin(513,5500,fs=self.input_rate*self.up,window=("kaiser",8))*self.up
        self.history=(len(self.h)-1+self.up-1)//self.up
        self.buffer=np.empty(0)
        self.count=0
        self.tick=0

    def push(self,audio):
        x=np.asarray(audio,dtype=float)
        if x.ndim!=1 or not np.all(np.isfinite(x)):
            raise ValueError("invalid audio")
        if not len(x):
            return np.empty(0)
        end=self.count+len(x)
        buf=np.concatenate((self.buffer,x))
        origin=self.count-len(self.buffer)
        ticks=np.arange(self.tick,end*self.up,self.down,dtype=np.int64)
        y=np.empty(len(ticks))
        for phase in range(self.up):
            sel=np.flatnonzero(ticks%self.up==phase)
            if len(sel):
                c=self.h[phase::self.up]
                ix=ticks[sel,None]//self.up-np.arange(len(c))-origin
                y[sel]=np.sum(buf[np.clip(ix,0,len(buf)-1)]*(ix>=0)*c,axis=1)
        self.tick+=len(ticks)*self.down
        self.count=end
        self.buffer=buf[-self.history:].copy()
        return y
