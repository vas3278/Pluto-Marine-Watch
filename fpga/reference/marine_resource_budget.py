"""Ideal lane budget for marine profiles; excludes memory stalls and control."""
import math
import json

def estimate(bins, clock_hz=100000000, channels=93):
    if bins not in (256,512,1024) or clock_hz < 50000:
        raise ValueError("invalid profile")
    taps=16*bins
    cycles=clock_hz//50000
    butterflies=bins//2*(bins.bit_length()-1)
    fir=math.ceil(taps/cycles)
    fft=math.ceil(butterflies/cycles)
    return dict(bins=bins,clock_hz=clock_hz,cycles_per_frame=cycles,
                fir_lanes=fir,fft_lanes=fft,ideal_dsp=2*fir+4*fft,
                ring_bytes=taps*4,coefficient_bytes=taps*2,
                fft_pingpong_bytes=bins*12,output_iq_bytes_s=channels*50000*4)

if __name__=="__main__":
    print(json.dumps([estimate(n,c) for n in (256,512,1024) for c in (100000000,150000000)],indent=2))
