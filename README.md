# Pluto Marine Watch v0.0.5

> Физическая RAM-приёмка Auto v2 выявила устойчивую перегрузку ARM (ENOBUFS через 8–41 с). PCM batch hotfix сохраняет 10 ms ШП и все 30 маршрутов, снижает callback overhead; прежний flash-кандидат отложен. [Новый RAM-комплект и проверка](installation/11_AREA06_AUTO_BATCH_RAM.md).

> Следующий source-only этап (26.12): первые 2 с физического голосового PCM принудительно закрыты, после паузы работает автоматический ШП без шкалы и калибровки; ручные дальности 0,5/1/2/5/10/20 NM + авто; очистка архивной истории без остановки RX при низкой DMA очереди. Собран новый RAM-комплект и отдельный проверенный офлайн flash-кандидат; старый Full Bench остаётся неизменным. Не записывать flash до физической приёмки и резервной копии. [Инструкция](installation/10_AREA06_FIRST_FLASH.md).


> Development branch: `architecture-marine-profiles`. Status updated 2026-12-26. Release version unchanged. Full Area06/30 RAM bench package supplied to the operator; no flash release. [Текущее состояние и приёмка](docs/AREA06_FULL_BENCH.md).

## Назначение

Автономный многоканальный морской VHF-приёмник на ADALM-Pluto: кандидатный каталог из 93 физических частот (87 NFM, 6 цифровых маршрутов) и действующий RAM-стенд Area06/30: до 30 активных частот одновременно (цель Standard/36 отдельно), включая цифровые, локальный кольцевой архив, ручное прослушивание и очередь перекрывающихся сообщений с двухсекундной паузой, браузерный интерфейс Marine/Geek. ПК необязателен: отдельный машинный поток предназначен для внешнего журнала и дальнейшей обработки. AIS1/2 декодируются на Pluto в опциональном режиме; DSC пока только IQ; ASR/перевод отложены до аппаратной приёмки. RX-only, не сертифицированное навигационное/GMDSS оборудование.

## Архитектура разработки

- Standard: 12.8 MS/s, FFT512/hop256, 25 kHz, LO159.025 MHz. Compact: 6.4 MS/s FFT256/hop128, экспериментальный.
- FPGA: generated profile SHA-256 fingerprint (32-bit hardware compatibility ID; Windows/Linux fingerprint regression PASS; canonical LF and cross-OS comparison pending), ADC CDC, PFB/FFT, NFM, squelch, PCM16 at 16 kHz, digital IQ, compact PMW2 and 8192-byte PMD1 pages, AXI-Lite epoch control.
- ARM: DMAengine, bounded native userspace queue 512 pages, Python/SQLite, local archive, independent admin and HTTP machine stream. Previous RAM image booted and received real RF; current full image awaits physical acceptance.
- Browser: Marine/Geek, direct live PCM, archive, automatic ratio-based FM squelch (no levels), IQ ZIP, manual reference coordinate, AIS relative map with NOAA WMM, operator AIS time sync and diagnostics; physical stability pending.
- ADI v0.38, Vivado 2022.2, exact submodule pins in [upstream lock](firmware/upstream-lock.json).

## Подтверждённое состояние

| Check | Result |
|---|---|
| Windows/Linux app and DSP tests | PASS |
| Standard/Compact RTL, ADC-to-PMD1/Python, AXI-Lite, reset CDC, controlled start/fault/restart/stop | [PASS](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47767914846) |
| Standalone ARM userspace Buildroot | [PASS](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47762362153) |
| ARM kernel driver object | [PASS](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47767278136) |
| Full board Area06, 30 routes / 100 MHz | Routed, WNS +0.009 ns, WHS +0.021 ns, zero setup/hold violations; prior RAM boot confirmed |
| Full RAM package 26 Dec | 76 host + 46 ARM emulation PASS; 100 NOAA references; current physical long-run pending |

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
- [Актуальная приёмка Standard 16/30 по ТЗ](docs/STANDARD16_ACCEPTANCE.md): dedicated RX-only board after stock+PMW exceeded the FPGA budget. Area06 closes 100 MHz on RX-only 30-slot board. Historical Area04/05 results remain in the acceptance record; latest RAM build is not yet a physical stability signoff.
- [ADI HDL integration](firmware/ADI_HDL_INTEGRATION.md) and [draft BD extension](firmware/pmw_pluto_bd.tcl)
- [Buildroot](firmware/BUILDROOT_PMW.md)
- [Epoch register ABI](protocol/EPOCH_CONTROL.md)
- [DMA integration](installation/05_ADI_DMA_INTEGRATION.md)
- [Marine/Geek and listening-first](docs/DESKTOP_SITUATION_CENTER.md)

Main and release version remain untouched; new code is reviewed and tested in the development branch. A full RAM-only bench package has been built and supplied separately; no flash release. [RAM loading](installation/08_AREA06_FULL_RAM.md).

Pinned HDL source staging: see [integration guide](firmware/ADI_HDL_INTEGRATION.md). Staging is not a build or flashable image.

External Vivado workflow: use the latest standalone Standard ZIP, extract it into a fresh directory and run `RUN_VIVADO.cmd` from a Vivado 2022.2 command prompt (Linux: `bash RUN_VIVADO.sh`). Return `PMW_Vivado_REPORTS.zip` even on failure; keep `PMW_Vivado_RESULT.zip` with checkpoints locally. Both launchers verify source SHA-256. The output is not a board bitstream.

Standard 04 (`8021bc0`) synthesized on XC7Z010: 38,689 LUT; placement was blocked by LUT limits, and synthesis WNS was −15.981 ns at 100 MHz. Standard 05 changes the input IQ memory mapping, packs PFB phase rows and pipelines the voice FIR while keeping the 36-route hardware geometry and protocols. Standard 05 brought the receiver down to 24,708 LUT after optimization; placement still exceeded 17,600. Standard 06 folds the FM CORDIC, pipelines squelch, and simplifies FFT addressing and DMA without changing the 36-route geometry or external protocols. Standard 06 reduced post-opt LUT to 18,398, with placement still blocked. Standard 07 routed in 16,300 LUT and 54.5 BRAM tiles, but setup at 100 MHz failed. Standard 08 registers the IQ/FFT feedback path. See [TODO](TODO.md#standard-08--разрыв-длинного-пути-ready) for evidence and pending checks.

Result inspection: `python firmware/inspect_vivado_result.py INPUT.zip PMW_Vivado_REPORTS.zip` checks the input manifest and any routed results. When placement fails, inspect the synthesis and post-opt utilization and synthesis timing reports directly. No hardware signoff until the separate board-level checks.

**Standard 09 (standalone):** optional `--standard-capacity 30` reduces the physical PCM/IQ collector and audio memory depth and keeps all six factory digital routes plus 24 voice routes. The 36-route default remains available. Both variants register I/Q before the power DSP, without changing FFT geometry or DMA formats. See [the synthesis notes](fpga/synthesis/README.md) for the probe and [TODO](TODO.md#standard-09--облегчённый-аппаратный-предел-30) for measured and pending checks.

**Standard 10 (standalone, 30 routes):** targets both incoming FFT timing paths found in the Standard 09 routed report: phase scaling from BRAM and routing/scheduling of the FFT bank ports. The factory route plan, FFT512/hop256, 12.8 MS/s and external formats are unchanged. Standalone physical timing for this revision still requires Vivado 2022.2.

**Standard 11 (standalone, 30 routes):** the FFT computes the write bank and row ahead of the butterfly result and routes working writes in parallel per bank. The 100 MHz target, 12.8 MS/s and external data formats are unchanged. The physical result must be measured in Vivado; see [TODO](TODO.md#standard-11--адресные-теги-и-параллельная-запись-fft).

**Standard 12 (standalone, 30 routes):** the folded FM gain runs in three stages and the DMA collector computes timestamps after route selection, preserving the wire formats. The Vivado exchange adds a compact routed timing breakdown by subsystem. The 100 MHz requirement is unchanged; see [TODO](TODO.md#standard-12--голосовой-тракт-и-метки-dma).
