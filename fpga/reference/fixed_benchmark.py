"""Fixed-point width study against a float PFB using identical quantized inputs and FIR."""
import json
import numpy as np
from fixed_pfb import FixedPFB,adc_quantize,FS,TAPS,HOP

def floating(x,bins,h,origin=0):
    k=np.arange(bins)
    out=[]
    for s in range(0,len(x)-TAPS+1,HOP):
        p=(x[s:s+TAPS]*h).reshape(-1,bins).sum(axis=0)
        out.append(np.fft.fft(p)*np.exp(-2j*np.pi*k*((origin+s)%bins)/bins))
    return np.asarray(out)

def test_signal(frames=128,origin=0):
    rng=np.random.default_rng(42)
    n=origin+np.arange(TAPS+HOP*(frames-1))
    return (.65*np.exp(2j*np.pi*250000*n/FS)+.0065*np.exp(-2j*np.pi*500000*n/FS)
            +.0001*np.exp(2j*np.pi*37500*n/FS)
            +.001/np.sqrt(2)*(rng.standard_normal(len(n))+1j*rng.standard_normal(len(n))))

def db(x):
    return float(20*np.log10(max(x,1e-15)))

def run(frames=128):
    x=test_signal(frames)
    i,q,_=adc_quantize(x,12)
    xq=(i+1j*q)/2047
    rows=[]
    for bins in (512,1024):
        for width in (18,20,22,24,26):
            p=FixedPFB(bins,data_bits=width)
            _,y=p.push(x)
            ref=floating(xq,bins,p.h/p.gain)
            err=y-ref
            rows.append(dict(bins=bins,data_bits=width,phase_shift=p.phase_shift,
                             saturations=p.fft.saturations,adc_clipped_components=p.adc_clipped_components,
                             rms_error_dbfs=db(np.sqrt(np.mean(abs(err)**2))),
                             max_error_dbfs=db(np.max(abs(err)))))
    return rows

if __name__=="__main__":
    print(json.dumps(run(),indent=2))
