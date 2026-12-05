# FIR optimization — stage 1

Measured in Python/SciPy using 262144 uniformly spaced frequency samples over 0–6.4 MHz, DC normalized. Passband 0–8 kHz, stopband 15 kHz–Nyquist. These are engineering comparison bands, not regulatory acceptance limits.

| Design | Worst passband loss dB | Worst stopband rejection dB |
|---|---:|---:|
| 8192 Hamming, 10 kHz | 0.24 | 55.48 |
| 8192 Kaiser beta 8, 10.5 kHz | 0.274 | 82.78 |

Quantized coefficients, shared scale uses peak signed range, normalization by integer sum:

| Bits | Passband loss dB | Stopband rejection dB |
|---:|---:|---:|
| 12 | 0.274 | 76.71 |
| 14 | 0.274 | 82.45 |
| 16 | 0.274 | 82.86 |
| 18 | 0.274 | 82.87 |

Select Kaiser beta 8, cutoff 10.5 kHz, 8192 coefficients. 14-bit coefficients are a candidate minimum for this filter; 16-bit is a conservative implementation baseline pending FFT and signal quantization. No change in FIR length or nominal operation count. The 12.5 kHz offset response is only -22.62 dB: this is not a narrow-channel filter. Retain separate service-specific processing.

Reproduce: python fpga/reference/filter_design.py
The script reports the candidate grid, coefficient widths and conservative signed accumulator width for a single real component with 16-bit inputs. This is coefficient-only quantization, not a complete fixed-point PFB. Frequency grid extrema are sampled, not formal continuous bounds.
