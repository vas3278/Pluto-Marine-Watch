# Stage 4: NFM near/far and service-specific filtering

Reproduce: python fpga/reference/near_far.py

50 ms at 12.8 MS/s, wanted audio tone 1000 Hz, interferer 1700 Hz, equal
deviations per case, carrier spacing 12.5/25 kHz. Fit recovered audio to
DC plus wanted sine/cosine; reported metric is 20 log10(norm(wanted tone) /
norm(residual)). Analyze 2000 samples at 50 kS/s after startup. This is
tone-to-residual, not calibrated receiver SINAD. A noiseless pure tone
may produce an extremely high metric; do not infer RF dynamic range.

Noiseless, +40 dB interferer, 3 kHz deviation, 25 kHz spacing:
old Hamming 6144: 60.13 dB; Hamming 8192: 71.04 dB; Kaiser 8192:
114.08 dB. The two old reported results are now reproducible with a
specified metric. At 12.5 kHz, +40 dB, 1.5 kHz deviation, wide profile
fails (-54.67 dB); narrow 5 kHz complex FIR after PFB gives 40.89 dB.
At 3 kHz deviation the narrow result is only 15.0 dB. Overlapping wide
emissions cannot be guaranteed to separate.

Illustrative 12-bit symmetric ADC quantizer, interferer amplitude 0.6,
wanted 0.6 / amplitude ratio, complex Gaussian noise RMS 0.001 (seed 42),
16-bit peak-scaled FIR coefficients, otherwise float processing:

| Spacing kHz | Deviation kHz | +20 dB | +40 dB |
|---|---:|---:|---:|
| 12.5 narrow | 1.5 | 57.43 | 40.09 |
| 12.5 narrow | 3.0 | 32.14 | 15.00 |
| 25 wide | 1.5 | 68.24 | 47.82 |
| 25 wide | 3.0 | 74.50 | 54.13 |

Use wide NFM profile on ordinary 25 kHz channels, narrow profile only
when explicitly configured for a narrow emission. These filter profiles
are engineering candidates, not verified regulatory masks. AIS/DSC must
have their own filters/demodulators; do not pass through NFM or voice
squelch. Actual ADC performance, overload, real RF, and digital error
rates remain to be tested.
