"""Reproduce dense/dual equivalence and host timing (not FPGA timing)."""
import json
from time import perf_counter
import numpy as np
from hybrid import HybridBank,TAPS,HOP

def run(frames=1024):
    rng=np.random.default_rng(42)
    n=TAPS+(frames-1)*HOP
    x=rng.standard_normal(n)+1j*rng.standard_normal(n)
    freqs=list(range(156000000,162050001,12500))
    a=HybridBank(freqs,"dual")
    b=HybridBank(freqs,"dense")
    start=perf_counter()
    t,u=a.push(x)
    middle=perf_counter()
    s,v=b.push(x)
    end=perf_counter()
    np.testing.assert_array_equal(t,s)
    np.testing.assert_allclose(u,v,atol=2e-12)
    return dict(frames=frames,channels=len(freqs),max_abs_error=float(np.max(abs(u-v))),
                rms_error=float(np.sqrt(np.mean(abs(u-v)**2))),
                dual_seconds=middle-start,dense_seconds=end-middle,
                dual_fir_products_s=819200000,dense_fir_products_s=409600000,
                dual_fft_butterflies_s=230400000,dense_fft_butterflies_s=256000000)

if __name__=="__main__":
    print(json.dumps(run(),indent=2))
