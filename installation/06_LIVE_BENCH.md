# Live bench stage A — stock Pluto, no firmware change

> Актуально 26.12.2026: Исторический stock-бенч, не инструкция загрузки текущего PMW. Текущий PMW — RX-only RAM-only Area06/30, см. 08. [Текущий статус](../docs/AREA06_FULL_BENCH.md).
Close SDR applications. Connect one Pluto over USB. Use Windows or Linux
with Python 3 and ADI libiio CLI tools on PATH. First use the existing
RX tuning and sample rate; do not unlock RF range or change firmware.
From repository root:
```sh
python tools/pluto_bench.py --out bench-stock
```
Default URI ip:192.168.2.1; override if needed. The script runs iio_info
and bounded iio_readdev for two RX scan channels, writes binary capture
and report. Expect 4 MiB for 1048576 complex samples if the standard
two little-endian 16-bit scan channels are present; verify format in
iio_info.txt. Report includes wall-clock capture throughput, not proven
continuous loss-free DMA throughput. No writes to flash, RF settings,
TX or boot environment. RX buffer allocation only. If capture fails,
send report.json, iio_info.txt and capture_stderr.txt after reviewing
device identifiers. Keep rx_iq.bin for offline DSP vectors.

Stage B: if marine extended tuning is already enabled, use existing
SDR software to set RX LO 159025000 and the chosen sample rate
(6400000 or 12800000), check readback, close the software, then repeat
capture in a new directory. No automatic range unlock or TX. USB may
be too slow for raw full-rate samples; a short capture does not prove
continuous reception. For later RF testing use a calibrated generator
and suitable attenuation into RX input, not a transmitter directly.

Stage C: standalone PMW synthesis and routed timing reports using
fpga/synthesis/synth_receiver.tcl. Requires Vivado and confirmed part.
Stage D: pinned ADI HDL integration, synthetic DMA loop test, driver
and recovery image. No PMW flashable image exists yet. Do not copy
standalone checkpoints or bitstreams into the Pluto update drive.

Reference: https://developer.analog.com/docs/system-level/software/libiio/cli.html
