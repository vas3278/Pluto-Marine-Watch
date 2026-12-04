"""Deterministic synthetic IQ, with amplitude defined relative to unit complex magnitude."""
import numpy as np

def nfm(fs, count, offset=0, tone=1000, deviation=3000, amplitude=1):
    t = np.arange(count)/fs
    return amplitude*np.exp(2j*np.pi*offset*t+1j*(deviation/tone)*np.sin(2*np.pi*tone*t))

def noise(count, rms, seed=1):
    rng = np.random.default_rng(seed)
    return rms/np.sqrt(2)*(rng.standard_normal(count)+1j*rng.standard_normal(count))
