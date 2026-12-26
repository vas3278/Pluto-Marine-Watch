# Changelog

## 2026-12-26 — Area06/30 Full Bench (development, RAM only)
- Exact Area06 PMD1 reset handshake source restored; 100 MHz board result retained.
- Consolidated embedded runtime, autostart/admin, SQL/live/archive, ZIP IQ, bounded DMA diagnostics and typed recovery, AIS receive decoder, manual reference/map/NOAA WMM2025, operator AIS time synchronization. No new flash or FPGA/kernel change.
- Package 76 host PASS/1 skip, 46 exact ARM QEMU tests, 100 WMM and Chromium 1280/360. Current physical 24h acceptance pending; clean Linux/native DMA source reconstruction pending. [Details](docs/AREA06_FULL_BENCH.md).


## 0.0.2
- Local scaffold, SQLite, demo journal, API and tests.

## 0.0.3
- Synthetic navigation, AIS targets and NMEA sentences.

## 0.0.4
- Local AIS plot, target selection, range and orientation; simulated CPA/TCPA and bearings.

## 0.0.5
- Read-only TCP/UDP NMEA input, checksum validation, RMC/GGA/HDT/HDG/VTG, reconnect and field expiry. AIS decoding pending.
