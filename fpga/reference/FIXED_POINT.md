# Stage 6: integer PFB reference

ADC model: symmetric signed 12-bit by default, configurable up to 16.
16-bit peak-scaled signed FIR coefficients, int64 reference accumulators;
conservative 41-bit FIR bound for 16-bit input. Per-phase preshift retains
one extra magnitude bit of headroom. Radix-2 FFT uses integer complex
butterflies, round-to-nearest ties away from zero for right shifts, one
bit of scaling per stage, explicit signed saturation counters. Twiddles
18-bit Q2.16 (unity represented exactly). ADC and coefficient rounding
uses NumPy ties-to-even. Phase correction also integer. Normalized float
output is evaluation only; push_integer exposes exact integer vectors.

Reproduce: python fpga/reference/fixed_benchmark.py
128 frames, deterministic strong/weak tones (amplitudes .65/.0065/.0001)
plus complex Gaussian noise RMS .001, 12-bit ADC. Compare against float
using identical ADC samples and quantized FIR coefficients, thereby
isolating arithmetic error after FIR coefficient quantization.

| FFT data bits | 512 RMS error dBFS | 1024 RMS error dBFS |
|---:|---:|---:|
| 18 | -90.58 | -84.49 |
| 20 | -102.81 | -96.74 |
| 22 | -114.84 | -108.89 |
| 24 | -125.89 | -120.83 |
| 26 | -131.58 | -131.05 |

No arithmetic saturation or ADC clipping in this experiment. Worst
absolute output error at 24 bits: -109.80 dBFS (512), -107.26 dBFS (1024).
Choose 24-bit FFT data, 18-bit twiddles, 16-bit coefficients as the
provisional RTL baseline. 22-bit remains a resource-saving candidate.
For epoch starts aligned to 256 samples, the output phase corrections
are exact sign/swap operations. Nonaligned epochs use the general
integer rotation in the reference.

Not an RF sensitivity measurement, not an FPGA synthesis report. Fixed
DDC, demodulation, channel filters and hardware timing remain open.
