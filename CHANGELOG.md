# Changelog

## 2026-12-26 — Auto v2 RAM build / flash candidate (физическая приёмка открыта)
- Голосовой SQL гарантированно закрыт первые 32 000 PCM samples каждого маршрута (2 с), transient PCM не попадает в live, архив или pre-roll. После стабилизации действует автоматический ШП на нормированной спектральной доле ВЧ шума; уровни и ручная калибровка удалены. IQ/AIS не задерживаются.
- Шкала карты 0,5/1/2/5/10/20 NM, Auto с запасом и гистерезисом, вне круга явно учитывается.
- Очистка полного архива без остановки: запрос из админки после подтверждения, owner writer на границе native DMA page, при давлении отказ, только история голоса/сообщений. Generation/монотонный cursor, активная запись начинает новое событие без прежнего pre-roll. IQ, AIS, SQL, live RX не прерываются. ARM QEMU 16 MB/4831 records: 16,8 ms; физическая длительная приёмка ещё нужна.

- Подписи радиуса на одной линии и HiDPI; архив 200 ms, live без изменения, 24-open-channel regression PCM identical. Реализован непрерывный автоматический FM SQL v2 без шкалы и калибровки, независимая оценка огибающей и hook только для архивной политики. Проверено реальное IQ, signed Q14 ARM companion, режимы AIS/recovery и 30-route QEMU; физическая приёмка впереди (см. [SQL redesign](docs/SQL_REDESIGN.md)).


- Подготовлены полные RAM/flash комплекты одинакового FIT; отдельная SF DFU утилита сохраняет пять разделов, дважды читает firmware, записывает только firmware после backup и проверяет чтение обратно; 14 mock tests. Flash не записан.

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
