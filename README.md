# Pluto Marine Watch v0.0.5

> Development branch: `architecture-marine-profiles`. Status updated 2026-12-07. Release version unchanged. No deployable firmware yet.

## Назначение

Автономный многоканальный морской VHF-приёмник на ADALM-Pluto: кандидатный каталог из 93 физических частот (87 NFM, 6 цифровых маршрутов) и аппаратная цель Standard 04: до 36 активных частот одновременно, включая цифровые, локальный кольцевой архив, ручное прослушивание и очередь перекрывающихся сообщений с двухсекундной паузой, браузерный интерфейс Marine/Geek. ПК необязателен: отдельный машинный поток предназначен для внешнего журнала и дальнейшей обработки. AIS/DSC должны декодироваться на Pluto; ASR/перевод отложены до аппаратной приёмки. RX-only, не сертифицированное навигационное/GMDSS оборудование.

## Архитектура разработки

- Standard: 12.8 MS/s, FFT512/hop256, 25 kHz, LO159.025 MHz. Compact: 6.4 MS/s FFT256/hop128, экспериментальный.
- FPGA: generated profile SHA-256 fingerprint (32-bit hardware compatibility ID; Windows/Linux fingerprint regression PASS; canonical LF and cross-OS comparison pending), ADC CDC, PFB/FFT, NFM, squelch, PCM16 at 16 kHz, digital IQ, compact PMW2 and 8192-byte PMD1 pages, AXI-Lite epoch control.
- ARM: dedicated DMAengine ring 256 pages (2 MiB), Python runtime/SQLite, local archive and HTTP UI/machine stream. Driver compiled, not tested on hardware.
- Browser: shared Marine/Geek, history/playback, pins, layouts, diagnostics; actual browser/Pluto performance acceptance pending.
- ADI v0.38, Vivado 2022.2, exact submodule pins in [upstream lock](firmware/upstream-lock.json).

## Подтверждённое состояние

| Check | Result |
|---|---|
| Windows/Linux app and DSP tests | PASS |
| Standard/Compact RTL, ADC-to-PMD1/Python, AXI-Lite, reset CDC, controlled start/fault/restart/stop | [PASS](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47767914846) |
| Standalone ARM userspace Buildroot | [PASS](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47762362153) |
| ARM kernel driver object | [PASS](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47767278136) |
| Board HDL/DT, full kernel, Vivado route, RF and boot | Pending |

Measured standalone compressed rootfs: 16,793,621 bytes (16.02 MiB), leaving 14,663,659 bytes of the nominal 30 MiB firmware partition before kernel/FPGA/FIT overhead. Stock ADI post-build omitted for this size probe; it is not bootable firmware. No claim of FPGA fit, physical timing, target throughput or VHF sensitivity.

## Запуск программного стенда

Python 3.10+, no third-party runtime dependencies. Legacy synthetic navigation demo:
```
python -m pmw.server --demo --db data/demo.sqlite
```
Open http://127.0.0.1:8080. Synthetic positions/targets are not real AIS. Negative TCPA means past closest approach; CPA constrained to future time. Legacy network NMEA mode: `python -m pmw.server --nmea tcp://192.0.2.10:10110` (replace example with authorized gateway), or `--nmea udp://127.0.0.1:10110`. Demo and network modes exclusive. Position/heading expire after 15 seconds. Localhost default, no authentication; do not expose to untrusted networks.

The desktop channel list is a frequency catalogue, not a radio's active plan. It retains all 93 marine entries and surfaces frequencies found only in saved recordings. History uses each event's recorded frequency, device and label; retuning a receiver does not rename its recordings.

For autonomous receiver and archive use [installation guide](installation/README.md), [runtime instructions](installation/07_AUTONOMOUS_RUNTIME.md) and [UI bench](installation/06_AUTONOMOUS_UI_BENCH.md). Never mix synthetic and live archives; external storage required for production. No release license approved yet.

## Тестирование
```
python -m unittest discover -s tests -v
python -m pip install -r fpga/reference/requirements.txt
python -m unittest discover -s fpga/reference -v
python fpga/testbench/run.py
```
RTL requires Icarus; physical FPGA checks require Vivado. Architecture references: [DSP decision](fpga/reference/ARCHITECTURE_DECISION.md), [filters](fpga/reference/FILTER_RESULTS.md), [hybrid channelizer](fpga/reference/HYBRID.md).

## Документация и план

- [TODO.md — подробный рабочий план и критерии приёмки](TODO.md)
- [ADI HDL integration](firmware/ADI_HDL_INTEGRATION.md) and [draft BD extension](firmware/pmw_pluto_bd.tcl)
- [Buildroot](firmware/BUILDROOT_PMW.md)
- [Epoch register ABI](protocol/EPOCH_CONTROL.md)
- [DMA integration](installation/05_ADI_DMA_INTEGRATION.md)
- [Marine/Geek and listening-first](docs/DESKTOP_SITUATION_CENTER.md)

Main and release version remain untouched; new code is reviewed and tested in the development branch. No flashable PMW firmware or download is available yet.

Pinned HDL source staging: see [integration guide](firmware/ADI_HDL_INTEGRATION.md). Staging is not a build or flashable image.

External Vivado workflow: CI job vivado-input generates standalone Standard/Compact ZIPs. Extract a single input ZIP, run RUN_VIVADO.cmd from Vivado 2022.2 command prompt (Linux: bash RUN_VIVADO.sh with zip installed), return PMW_Vivado_RESULT.zip even on failure. No board bitstream in this first stage. Generator: firmware/package_vivado.py. Archive tests added; CI and external launcher execution pending. Linux input verification and result validation still open.

Standalone input ZIP production confirmed in [CI 47772417008](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47772417008#artifacts). Result inspection: `python firmware/inspect_vivado_result.py INPUT.zip RESULT.zip`; compares original manifest, reports exit/version/missing reports and recognized routed utilization/setup/hold metrics. Manual DRC/timing review required. New result fixtures and Linux launcher mock tests pending CI; Windows launcher mock and Linux input checksum verification remain open.

Latest exchange update: both launchers now validate source SHA-256 before invoking Vivado; checksum failure produces a diagnostic RESULT ZIP. Mock success/failure/tamper tests added for Windows/Linux; CI pending. Use latest successfully tested input artifact, not earlier packages. No actual Vivado run yet.
