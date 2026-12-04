"""Streaming FM discriminator and audio lowpass/decimator."""
import numpy as np
from scipy.signal import firwin, lfilter

class FM:
    def __init__(self, fs=50000, deviation=5000, audio_cutoff=3000, decimation=1):
        if deviation <= 0 or decimation < 1 or not 0 < audio_cutoff < fs/(2*decimation):
            raise ValueError("invalid FM configuration")
        self.scale = fs/(2*np.pi*deviation)
        self.h = firwin(129,audio_cutoff,fs=fs)
        self.zi = np.zeros(len(self.h)-1)
        self.previous = None
        self.count = 0
        self.decimation = decimation

    def push(self, iq):
        x = np.asarray(iq,dtype=complex)
        if x.ndim != 1 or not np.all(np.isfinite(x)):
            raise ValueError("invalid IQ")
        if not len(x):
            return np.empty(0)
        prev = x[0] if self.previous is None else self.previous
        audio = np.angle(x*np.conj(np.r_[prev,x[:-1]]))*self.scale
        self.previous = x[-1]
        y,self.zi = lfilter(self.h,[1.],audio,zi=self.zi)
        keep = (self.count+np.arange(len(x)))%self.decimation==0
        self.count += len(x)
        return y[keep]
