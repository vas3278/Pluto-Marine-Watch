"""Reproduce marine FIR comparison using the existing synthetic near/far model."""
import json
import numpy as np
from scipy.signal import firwin, freqz
from filter_design import quantize
from near_far import signal, recover

def run():
    rows = []
    for taps in (4096,6144,8192):
        h = firwin(taps,10500,fs=12800000,window=("kaiser",8))
        f, H = freqz(h,worN=262144,fs=12800000)
        db = 20*np.log10(np.maximum(abs(H),1e-15))
        q,g = quantize(h,16)
        rows.append(dict(taps=taps, passband_loss_db=float(-db[f<=8000].min()),
                         stopband_rejection_db=float(-db[f>=15000].max()),
                         near_far=[dict(deviation=dev,**recover(signal(25000,dev,40,True),q/g,"wide"))
                                   for dev in (1500,3000)]))
    return rows

if __name__ == "__main__":
    print(json.dumps(run(),indent=2))
