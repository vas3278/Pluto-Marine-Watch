"""Reproducible FIR design and coefficient-only quantization experiments."""
import json
import numpy as np
from scipy.signal import firwin, freqz

FS=12_800_000
TAPS=8192
CUTOFF=10_500
BETA=8.0
GRID=262144

def primary_coefficients():
    return firwin(TAPS,CUTOFF,fs=FS,window=("kaiser",BETA))

def quantize(h,bits):
    """Signed integer coefficients with a shared scale; return integers and DC gain."""
    if bits < 2 or bits > 30:
        raise ValueError("invalid coefficient width")
    h=np.asarray(h,dtype=float)
    peak=np.max(np.abs(h))
    if not np.isfinite(peak) or peak<=0:
        raise ValueError("invalid coefficients")
    q=np.rint(h/peak*((1<<(bits-1))-1)).astype(np.int64)
    gain=int(q.sum())
    if gain<=0:
        raise ValueError("invalid DC gain")
    return q,gain

def metrics(h):
    f,H=freqz(h,worN=GRID,fs=FS)
    d=20*np.log10(np.maximum(np.abs(H),1e-15))
    p=d[f<=8000]
    _,centers=freqz(h,worN=[12500,25000],fs=FS)
    return dict(passband_loss_db=float(-p.min()),passband_peak_db=float(p.max()),
                stopband_rejection_db=float(-d[f>=15000].max()),
                adjacent_12500_db=float(20*np.log10(max(abs(centers[0]),1e-15))),
                adjacent_25000_db=float(20*np.log10(max(abs(centers[1]),1e-15))))

def run():
    baseline=firwin(TAPS,10000,fs=FS)
    candidates=[]
    for length in (6144,8192,10240,12288):
        for cutoff in (9750,10000,10250,10500,10750,11000):
            for beta in (5,6,7,8):
                h=firwin(length,cutoff,fs=FS,window=("kaiser",beta))
                candidates.append(dict(taps=length,cutoff=cutoff,beta=beta,**metrics(h)))
    h=primary_coefficients()
    widths=[]
    for bits in (12,14,16,18):
        q,gain=quantize(h,bits)
        # Bound for signed 16-bit input, per real component, before normalization.
        bound=32768*int(np.abs(q).sum())
        widths.append(dict(bits=bits,dc_gain=gain,accumulator_bits=bound.bit_length()+1,
                           **metrics(q/gain)))
    return dict(fs=FS,grid=GRID,baseline=metrics(baseline),selected=metrics(h),
                quantized=widths,candidates=candidates)
if __name__=="__main__":
    print(json.dumps(run(),indent=2))
