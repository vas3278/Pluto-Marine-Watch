"""Floating-point streaming analysis bank; absolute sample indices, no implicit gaps."""
import numpy as np
from scipy.signal import firwin, lfilter

class PFB:
    def __init__(self, fs=12800000, bins=512, hop=256, taps_per_bin=12, cutoff=10000, shift=0, window='hamming', selected_bins=None):
        if bins < 2 or not 0 < hop <= bins or taps_per_bin < 2 or not 0 < cutoff < fs/2:
            raise ValueError("invalid configuration")
        self.fs, self.bins, self.hop, self.shift = fs, bins, hop, shift
        self.length = bins*taps_per_bin
        self.h = firwin(self.length, cutoff, fs=fs, window=window)
        self.selected_bins = np.arange(bins) if selected_bins is None else np.asarray(selected_bins)
        if self.selected_bins.ndim != 1 or self.selected_bins.dtype.kind not in 'iu' or np.any(self.selected_bins < 0) or np.any(self.selected_bins >= bins) or len(np.unique(self.selected_bins)) != len(self.selected_bins):
            raise ValueError('invalid selected bins')
        self.frequencies = np.fft.fftfreq(bins, 1/fs)[self.selected_bins]+shift
        self.buffer = np.empty(0, complex)
        self.start = 0
        self.received = 0
        self.k = self.selected_bins

    def push(self, iq):
        x = np.asarray(iq, dtype=complex)
        if x.ndim != 1 or not np.all(np.isfinite(x)):
            raise ValueError("invalid IQ")
        if self.shift:
            x = x*np.exp(-2j*np.pi*self.shift*np.arange(self.received,self.received+len(x))/self.fs)
        self.received += len(x)
        x = np.concatenate((self.buffer,x))
        count = max(0, (len(x)-self.length)//self.hop+1)
        y = np.empty((count,len(self.selected_bins)),complex)
        starts = self.start+np.arange(count,dtype=np.int64)*self.hop
        for i,s in enumerate(starts):
            p = (x[i*self.hop:i*self.hop+self.length]*self.h).reshape(-1,self.bins).sum(axis=0)
            y[i] = np.fft.fft(p)[self.selected_bins]*np.exp(-2j*np.pi*self.k*(s%self.bins)/self.bins)
        consumed = count*self.hop
        self.buffer = x[consumed:].copy()
        self.start += consumed
        return starts+(self.length-1)/2,y

class DDC:
    def __init__(self, fs, offset, decimation=256, taps=6145, cutoff=10000):
        if fs <= 0 or decimation < 1 or taps < 3 or not 0 < cutoff < fs/(2*decimation) or abs(offset)+cutoff >= fs/2:
            raise ValueError("invalid configuration")
        self.fs,self.offset,self.decimation = fs,offset,decimation
        self.h = firwin(taps,cutoff,fs=fs)
        self.zi = np.zeros(taps-1,complex)
        self.received = 0

    def push(self, iq):
        x = np.asarray(iq,dtype=complex)
        if x.ndim != 1 or not np.all(np.isfinite(x)):
            raise ValueError("invalid IQ")
        if not len(x):
            return np.empty(0),np.empty(0,complex)
        n = self.received+np.arange(len(x),dtype=np.int64)
        y,self.zi = lfilter(self.h,[1.],x*np.exp(-2j*np.pi*self.offset*n/self.fs),zi=self.zi)
        self.received += len(x)
        keep = n%self.decimation==0
        return n[keep]-(len(self.h)-1)/2,y[keep]
