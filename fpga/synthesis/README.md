# Stage 7 — FPGA feasibility and verified arithmetic building blocks

Target ADALM-Pluto XC7Z010: 80 DSP48E1, 2.1 Mb BRAM, 512 MB DDR
(https://developer.analog.com/docs/system-level/tools/pluto/devs/specs/).
Each DSP48E1 has 25x18 signed multiplier and 48-bit accumulator
(https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Digital-Signal-Processing-DSP-Slice).
Stock RF tuning range is 325 MHz–3.8 GHz; 156 MHz remains an unverified
out-of-spec use case. Do not claim RF acceptance.

At 100 MHz, 2000 cycles per 50 kframe/s. Minimum independent lanes
assuming ideal scheduling: five complex FIR MACs (10 DSP multipliers)
and two/three butterflies (8/12 real multipliers) for 512/1024 bins.
The estimated 18/22 DSP is not mapped utilization; memory access,
pipeline stalls, logic, BRAM banking, stock HDL, and other DSP can
increase resource use. A 485-channel 1s PCM pre-roll is 15.52 MB,
far beyond BRAM; keep it in DDR with explicit loss counters.

Initial SystemVerilog primitives: complex FIR MAC (16-bit samples and
coefficients, 48-bit accumulators) and pipelined 24-bit FFT butterfly
(18-bit Q2.16 twiddles, rounding, saturation, valid and bubble handling).
The testbench uses deterministic Python integer golden vectors and
Icarus Verilog; CI invokes fpga/testbench/run.py. These are arithmetic
building blocks only, not a complete PFB. Next: banked delay RAM and
coefficient ROM, frame scheduler, bit reversal and FFT RAM/twiddle ROM,
phase correction, AXI/DMA and complete fixed-reference vectors.

Standalone Vivado synthesis (requires installed licensed/supported tools):
vivado -mode batch -source fpga/synthesis/synth_primitives.tcl -tclargs pmw_fft_butterfly
vivado -mode batch -source fpga/synthesis/synth_primitives.tcl -tclargs pmw_fir_mac
No synthesis or timing report is supplied until actually run. No
flashable image, no modifications to Pluto firmware, no TX.

For the lean Standard feasibility probe, generate a hardware cap of 30
physical routes (including up to 30 IQ routes), not merely a runtime plan:
```sh
python firmware/package_vivado.py --profile standard --standard-capacity 30 --out PMW_Standard09_30.zip
python fpga/testbench/e2e.py --smoke --standard-capacity 30 --core-mhz 95 --work-dir build/standard30-smoke
```
The factory probe keeps all six digital routes and the 24 highest-priority
voice routes. The FFT, ADC rate, channel spacing and transport formats remain
unchanged. The 30-slot profile has a distinct hardware ID. This is a standalone
XC7Z010 comparison, not a Pluto firmware or a tested runtime/board configuration.
