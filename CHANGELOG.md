# Changelog

## 26.12.2026 — физическая приёмка Auto v2: PCM batch (RAM only)

- На Pluto новое авто-ШП закрыло все 24 голосовых маршрута (архив пуст), но ARM не удерживал поток: ENOBUFS 105 при 512 страницах, два раза за 37,95/40,60 с без AIS, затем за 7,96 с с AIS. Автозапуск, админка и DFU RAM работали; flash не записан. Корень выявленного ограничения — горячий userspace PCM/native callback path; CPU одного ядра почти полностью занят, не ошибка FPGA timing.
- На native PMD1 пути Auto v2 объединены PCM callbacks в 640 samples (40 ms), внутри остаются прежние 160 samples/10 ms, прежний нативный ABI2 ELF. RF watermark хранит ограниченные интервалы по 160, объединяет одинаковую валидность и точно закрывает пропущенное/невалидное окно; будущая пользовательская archive policy сохраняет 160-контракт. Дополнительная задержка буферизации максимум 30 ms, live и архив пороги/PCM не меняются. Неподтверждённый хвост при fault/stop остаётся неизвестным; при аварии может быть до 30 ms дополнительного невыданного PCM. `ingest_blocks` теперь считает более крупные callbacks; сравнивать страницы/сек и IQ. Поле `squelch.pcm_batch_samples` подтверждает режим.
- ARM QEMU exact DFU userland, 13,63 s / 5 016 полных PMD1 страниц, чистый EOF: quiet 5,436→2,803 CPU s, one-open 5,679→3,634, 24-open 6,159→4,503; при реальном IQ двух AIS каналов и 24 synthetic voice 5,496→3,432. PCM по каждому из 24 каналов SHA равны, 4 465 920 archive samples, 4 088 832 IQ samples, реальная CRC-valid AIS1 type 1 сохранена, ошибки отсутствуют; 32 712→8 208 callbacks. Это сравнительный QEMU тест, не измерение Pluto. 187 host PASS/11 skips (native/fixtures), 10 ARM PASS; удалённый CI не запускался. Новый regression включён в существующий CI unittest discovery. [Evidence](firmware/ram_overlay/auto_batch_validation.json).
- RAM-only образ: только `pmw/fm_squelch.py` и `pmw/receiver_service.py` изменены относительно Auto v2; FPGA/Linux/DTB все ELF сохранены. Старый flash-кандидат **не использовать**. Первая запись flash после физической проверки новой RAM сборки и проверенной резервной копии. [Инструкция](installation/11_AREA06_AUTO_BATCH_RAM.md).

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
