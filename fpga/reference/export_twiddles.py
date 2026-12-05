"""Export Q2.16 FFT twiddles in packed real/imaginary hexadecimal format."""
import math
from pathlib import Path
from fixed_pfb import FixedFFT

def export_twiddles(path, n):
    model=FixedFFT(n)
    words=[]
    for k in range(n//2):
        r,i=map(int,model.twiddle(-2*math.pi*k/n))
        words.append(f"{((r&0x3ffff)<<18)|(i&0x3ffff):09x}")
    Path(path).write_text("\n".join(words)+"\n")
    return words
