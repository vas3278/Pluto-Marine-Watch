"""Generate centered exact 96/125 polyphase coefficient table (SciPy firwin)."""
import scipy.signal as s
import numpy as np
h=s.firwin(2501,1./125,window=('kaiser',5.0)).astype(np.float32)*96
with open('resample_coeff.h','w') as f:
    f.write('/* scipy firwin(2501,1/125,window=(kaiser,5))*96; exact 96 phase bank, ascending input order. */\nstatic const unsigned char phase_hi[96]={')
    f.write(','.join(str((p+1250)//96) for p in range(96))+'};\nstatic const unsigned char phase_count[96]={')
    f.write(','.join(str((p+1250)//96-(-((1250-p)//96))+1) for p in range(96))+'};\nstatic const float phase_coeff[96][27]={\n')
    for p in range(96):
        hi=(p+1250)//96;lo=-((1250-p)//96)
        arr=[h[p+1250-96*k] for k in range(lo,hi+1)]
        assert len(arr)<=27
        f.write('{'+','.join(f'{v:.10e}f' for v in arr)+'},\n')
    f.write('};\n')
