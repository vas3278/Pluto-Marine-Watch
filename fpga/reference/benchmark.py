"""Measure worst response across the configured engineering grid, plus adjacent leakage."""
import json
import numpy as np
from scipy.signal import freqz
from streaming import PFB

def main():
    variants = [("512",PFB()),("1024",PFB(bins=1024,hop=512,taps_per_bin=12,cutoff=5000)),("512+shift",PFB())]
    offsets=np.arange(-3025000,3025001,12500)
    results=[]
    for name,p in variants:
        step=p.fs/p.bins
        spacing=12500 if name=="512+shift" else step
        error=offsets-np.round(offsets/spacing)*spacing
        def db(freq):
            _,h=freqz(p.h,worN=np.asarray(freq),fs=p.fs)
            return 20*np.log10(np.maximum(abs(h),1e-15))
        results.append(dict(variant=name,grid_points=len(offsets),worst_center_db=float(min(db(error))),
            response_3khz_db=float(db([3000])[0]),response_8khz_db=float(db([8000])[0]),
            adjacent_12500_db=float(db([12500])[0]),adjacent_25000_db=float(db([25000])[0]),
            fft_per_second=p.fs/p.hop*(2 if name=="512+shift" else 1)))
    print(json.dumps(results,indent=2))
if __name__=="__main__":
    main()
