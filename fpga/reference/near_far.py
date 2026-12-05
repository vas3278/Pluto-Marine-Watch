"""Reproducible two-tone FM near/far experiment; synthetic, not RF SINAD."""
import json
import numpy as np
from scipy.signal import firwin,fftconvolve
from filter_design import FS,primary_coefficients,quantize
from signals import nfm,noise
from channel_filter import ChannelFilter
from fm import FM

HOP=256
RATE=FS//HOP
COUNT=640000

def signal(separation,deviation,interferer_db,adc=False):
    wanted=nfm(FS,COUNT,0,1000,deviation)
    other=nfm(FS,COUNT,separation,1700,deviation)
    ratio=10**(interferer_db/20)
    if not adc:
        return wanted+ratio*other
    x=.6/ratio*wanted+.6*other+noise(COUNT,.001,42)
    # Symmetric illustrative 12-bit quantizer, not measured AD9363 behavior.
    return (np.rint(np.clip(x.real,-1,1)*2047)+1j*np.rint(np.clip(x.imag,-1,1)*2047))/2047

def recover(x,h,profile):
    # For the zero-offset PFB bin, symmetric valid convolution equals the
    # windowed PFB output; keep the same hop and discard startup transients.
    z=fftconvolve(x,h,mode="valid")[::HOP]
    z=ChannelFilter(profile).push(z)
    a=FM(RATE,5000).push(z)[300:2300]
    t=np.arange(len(a))/RATE
    X=np.column_stack([np.ones(len(a)),np.cos(2*np.pi*1000*t),np.sin(2*np.pi*1000*t)])
    coef=np.linalg.lstsq(X,a,rcond=None)[0]
    tone=X[:,1:]@coef[1:]
    residual=a-X@coef
    return dict(tone_to_residual_db=float(20*np.log10(np.linalg.norm(tone)/max(np.linalg.norm(residual),1e-15))),
                tone_rms=float(np.linalg.norm(tone)/np.sqrt(len(a))))

def run():
    old12=firwin(6144,10000,fs=FS)
    old16=firwin(8192,10000,fs=FS)
    h=primary_coefficients()
    q,g=quantize(h,16)
    rows=[]
    for separation in (12500,25000):
        for deviation in (1500,3000):
            for db in (20,40):
                x=signal(separation,deviation,db)
                for name,coef,profile in (("old12",old12,"wide"),("old16",old16,"wide"),
                                          ("kaiser",h,"wide"),("kaiser",h,"narrow")):
                    rows.append(dict(separation=separation,deviation=deviation,interferer_db=db,
                                     adc_model=False,filter=name,profile=profile,**recover(x,coef,profile)))
                profile="narrow" if separation==12500 else "wide"
                rows.append(dict(separation=separation,deviation=deviation,interferer_db=db,
                                 adc_model=True,filter="kaiser16",profile=profile,
                                 **recover(signal(separation,deviation,db,True),q/g,profile)))
    return rows

if __name__=="__main__":
    print(json.dumps(run(),indent=2))
