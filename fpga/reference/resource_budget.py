"""Ideal arithmetic lower bounds, no claim of mapped FPGA utilization."""
import json
import math
from filter_design import FS,TAPS
HOP=256

def estimate(bins,clock_hz=100_000_000,adc_bits=12,channels=485):
    frame_rate=FS//HOP
    cycles=clock_hz//frame_rate
    if bins not in (512,1024) or cycles<1:
        raise ValueError("invalid design")
    butterflies=bins//2*(bins.bit_length()-1)
    fir_lanes=math.ceil(TAPS/cycles)
    fft_lanes=math.ceil(butterflies/cycles)
    return dict(bins=bins,clock_hz=clock_hz,cycles_per_frame=cycles,
                fir_lanes=fir_lanes,fft_lanes=fft_lanes,
                fir_dsp=2*fir_lanes,fft_dsp=4*fft_lanes,
                ideal_lane_dsp=2*fir_lanes+4*fft_lanes,
                input_ring_bytes=TAPS*2*adc_bits//8,
                coefficient_bytes=TAPS*16//8,
                single_fft_buffer_bytes=bins*2*24//8,
                iq_output_bytes_s=channels*50000*4,
                pcm_pre_roll_bytes=channels*16000*2)

if __name__=="__main__":
    print(json.dumps([estimate(n,c) for n in (512,1024) for c in (100000000,150000000)],indent=2))
