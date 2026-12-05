# DSP architecture decision — 2026-12-05

Status: agreed design direction; implementation and hardware acceptance pending.

## Marine core
Target original 2018 ADALM-Pluto (likely Rev.B, XC7Z010, AD9363, one usable ARM core assumed). Extended tuning to 70 MHz is reported by owner, not verified. Do not assume extended analog bandwidth or second RX/core.

Use a fixed, deduplicated physical-frequency table from ITU Radio Regulations Appendix 18 (2024 edition, applicable amendments and notes to be checked). Include both duplex legs, AIS, DSC and applicable ASM/VDES allocations. Regional and transitional assignments must be explicit. Approximately 90 frequencies is a planning estimate, not a normative count. Generate FFT masks and decoder routing from integer-Hz table; verify every entry against official source before deployment. Wideband VDES needs separate appropriately wide routing. No scanning in Marine mode. The 485-point engineering grid is test-only.

Baseline: 12.8 MS/s, LO 159025000 Hz, FFT 512, hop 256, 25 kHz spacing, 50 kS/s output. Select only configured bins before downstream demodulation/DMA. Retain Kaiser beta 8, 8192 taps, cutoff 10.5 kHz and 16-bit coefficients as reference; compare 4096 taps (512 x 8) against reference before reducing filter quality. Compare 6.4 MS/s / FFT 256 only after RF edge/alias tests. At 50k frames/s, 512 x 8 requires 204.8M complex-by-real products/s and 115.2M radix-2 butterflies/s; 512 x 16 requires 409.6M products/s. Counts are not synthesis utilization.

## Profiles and user channels
- Marine: fixed marine table, continuous reception; optional user channels only inside validated usable passband and available resource budget.
- Marine+: experimental 25.6 MS/s, LO 153200000 Hz, FFT 1024, hop 512, 25 kHz grid, 50 kS/s, covering 144–162.05 MHz subject to RF and FPGA validation. No automatic fallback that interrupts marine reception.
- Custom: explicit operator-selected alternative RF profile (e.g. river 300 MHz, 406 MHz beacon, 433 or 460 MHz); replaces Marine on a single RF chain. No promise of simultaneous distant bands.
- Multi-RX: future server aggregation of independently tuned receivers; not a second physical RX on the 2018 Pluto.

User channels specify integer frequency_hz, name, modulation/decoder, bandwidth_hz, enabled, squelch, recording and optional ASR. Validate full occupied bandwidth against measured usable passband, decoder support and resource limits. Exact-grid channels reuse PFB outputs; off-grid channels use optional bounded DDC from raw IQ or sufficiently wide intermediate signal. Never retune or displace Marine channels implicitly. Unsupported requests are rejected with reason. 406 MHz beacon decoding is specialized and not a certified distress alert system.

## Next implementation gates
1. Verify and encode official Appendix 18 table; tests for uniqueness, both duplex legs, special allocations, bin mapping and profile limits.
2. Benchmark 512 x 8 vs 512 x 16 with realistic near/far FM, AIS/DSC, offsets, clipping and fixed-point quantization. Preserve prior measured reference until acceptance.
3. Implement selected-bin routing, continuous timestamps, loss counters, per-channel noise/squelch and pre-roll.
4. Synthesize full RTL including FFT, memory, DMA and demodulation; verify timing and resource reserve on XC7Z010.
5. Measure actual 2018 Pluto RF sensitivity, usable bandwidth, overload and continuous operation; only then enable Marine+.
6. Implement bounded auxiliary DDC and Custom profiles; multi-receiver support later.

## Autonomous receiver service

Pluto hosts an independent receiver web UI, per-channel audio pre-roll,
bounded local event archive and resumable live/replay API. The external
server consumes the same record contract for higher-level processing.
See [receiver service contract](../../docs/PLUTO_RECEIVER_SERVICE.md).
Do not require the external server for reception or recording. AIS1/AIS2 and VHF DSC channel 70 are decoded on Pluto; route their complex samples before voice-only DSP. Local validated digital events share the durable receiver log and replay API with audio events.

## Historical decision (superseded where conflicting)

# DSP architecture decision — 2026-12-04

Status: provisional baseline for further development, not hardware acceptance.

## Decision
Use oversampled PFB 512 × 16 as primary 25 kHz bank, with parallel DDC for configured off-grid frequencies. No scanning. If the number of off-grid frequencies is large, compare against PFB 1024 and dual shifted banks before selecting RTL. The 485-point engineering grid is not a regulatory channel plan.

| Parameter | Baseline |
|---|---|
| Input complex sample rate | 12.8 MS/s |
| LO | 159.025 MHz |
| FFT | 512 |
| Taps per phase | 16 |
| FIR length | 8192 |
| Hop | 256 |
| Output per bin | 50 kS/s |
| Prototype cutoff | 10 kHz |
| FIR group delay | 319.96 us |

Use service-specific filters for NFM, AIS GMSK and DSC FSK. Preserve continuous phase, timestamps, pre-roll and loss counters. Off-grid DDC must run concurrently and access input IQ or a sufficiently wide intermediate signal; a narrow PFB output cannot restore rejected frequencies.

## Prior comparison (reported, not independently reproduced)
Previous chat reported the following synthetic FM results for a +40 dB adjacent interferer at 25 kHz separation (1 kHz wanted tone, 1.7 kHz interferer, 3 kHz deviation, 50 ms):
- PFB 512 x 16 / 50 kS/s: 71 dB
- PFB 1024 x 12 / 50 kS/s: 63.6 dB
- PFB 512 x 12 / 50 kS/s: 60 dB
- PFB 1024 x 16 / 25 kS/s: 39.2 dB
- PFB 1024 x 12 / 25 kS/s: 31 dB
- PFB 1024 x 12 narrow filter: 32.9 dB

These figures are historical discussion notes, not validated benchmark artifacts. Do not use as acceptance evidence until reproducible scripts, metric definition and raw outputs exist. The existing CI passed on ac771e0 (run 47406855542), but does not establish these measurements. Wide FM at 12.5 kHz separation may overlap substantially; use modulation-specific passbands and verify with realistic vectors.

## Computational comparison
Direct floating-point operation counts (not RTL resource estimates):
| Configuration | Complex samples × real FIR coefficient products/s | Radix-2 FFT butterflies/s |
|---|---:|---:|
| 512 x 12, hop 256 | 307.2 M | 115.2 M |
| 512 x 16, hop 256 | 409.6 M | 115.2 M |
| 1024 x 12, hop 512 | 307.2 M | 128 M |
| 1024 x 16, hop 512 | 409.6 M | 128 M |
| 1024 x 12, hop 256 | 614.4 M | 256 M |
| dual 512 x 16, hop 256 | 819.2 M | 230.4 M |

## Next gates
- Reproduce reported measurements with checked-in scripts, sweep full passband and stopband, define SINAD/audio error metric.
- Optimize FIR using Kaiser/equiripple, compare coefficient widths 12/14/16/18 bits.
- Implement hybrid routing and test all 485 engineering points without scanning; quantify DDC crossover cost.
- Test simultaneous modulated near/far signals at 12.5 and 25 kHz, AIS and DSC, DC spur, clipping, frequency offset.
- Per-channel power/noise/SNR, adaptive squelch, PCM pre-roll and 16 kHz resampling.
- Fixed-point model, RTL synthesis and timing, actual Pluto RF measurements and DMA load.

No hardware readiness or full-band simultaneous reception is claimed.

## Revision: optimized prototype and dense-grid routing
The primary baseline now uses Kaiser beta 8, cutoff 10.5 kHz, same 8192
taps; see FILTER_RESULTS.md. Coefficient baseline 16 bits, candidate 14.
For dense 12.5 kHz grids use a single 1024 x 8 bank, hop 256 (75% overlap),
50 kS/s output. It is algebraically equivalent to the two shifted 512 banks
with this common prototype, but halves FIR coefficient products (409.6
versus 819.2 million/s); radix-2 FFT butterflies increase from 230.4 to
256 million/s. This revises the initial dual-bank fallback, not the primary
sparse-grid architecture. DDC remains for arbitrary frequencies and the
single intermediate frequency in the reference heuristic. Resource/timing
crossover still requires synthesis. No scanning.
