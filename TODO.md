# TODO — Pluto Marine Watch

## Дополнения к следующему RAM образу — source-only
- [x] Закрытие голосового SQL на первые 32 000 per-route sample (2 с), исключение startup pre-roll, обычный запуск сразу использует автоматический ШП без сохранённых уровней и калибровки; IQ/AIS без паузы.
- [x] Ручной радиус 0,5–20 NM и Auto с запасом и гистерезисом.
- [x] Очистка истории без остановки DMA/AIS: writer transaction, новое archive ID, активные записи нарезаются с момента очистки; 16 MB в ARM QEMU за 16,8 ms, отказ при высоком backlog или конфликте SQLite.
- [x] 171 host PASS / 1 fixture skip, 38 ARM QEMU tests, браузер 1280/360 с реальным HTTP и проверкой наложений, JS и WMM.
- [x] Подписи радиуса вдоль одной диагональной линейки, избегание целей/компаса, HiDPI canvas. 1280/360 HTTP browser checks.
- [x] Архивные PCM блоки 200 мс (live прежний): в 6-секундном all-open тесте 1440→720 записей, 62→32 транзакций, PCM и границы побитно сохранены; QEMU ARM CPU 0,925→0,677 с.
- [x] FM auto v2 заменяет v1: доля энергии ВЧ шума относительно AC PCM, без старых уровней, файлов floor или выбора чувствительности. Нативный ARM ABI2, независимая огибающая, архивная политика расширяема. На 5 реальных шумовых записях 0% открытия, на контрольном тоне 100%; при изменении масштаба PCM 1/8…1 сохраняется решение. [Измерения](docs/SQL_REDESIGN.md).
- [x] FM auto v2: 182 host PASS / 1 fixture skip, 12 ARM QEMU PASS, 1280/360 браузер; 30-route mixed replay PCM/IQ/AIS parity, один сигнал сохранён вместо 24 шумовых записей. CI зарегистрирован, удалённый запуск не выполнялся.
- [ ] Проверить физический Pluto с реальной слабой речью, помехами и всеми 30 маршрутами; только после этого подбирать voice-policy. Физический запас CPU не подтверждён.
- [x] По команде собран полный RAM-образ auto v2 и отдельный flash-кандидат одинакового FIT. Проверены 1473→1476 CPIO entries, 1462 неизменных записей, FPGA/Linux/DTB/DMA/AIS совпадают; 31 ARM тест из точного упакованного FIT. Предыдущий образ остаётся доступен.
- [x] Подготовлена процедура первого flash и восстановления: отдельный SF DFU tool, backup пяти разделов, два чтения firmware, запись только firmware, readback до выхода, проверка фактического U-Boot. 14 mock tests PASS; никаких операций с реальным прибором не выполнялось.
- [x] Физическая RAM загрузка auto v2 и автозапуск; приём не выдержал поток, ENOBUFS через 8–41 с, flash не писали.
- [x] PCM callback transport 160→640 без изменения 10 ms окон: RF validity spans и fail-closed regression, QEMU 27–48% CPU меньше, 187 host/10 ARM PASS. [Evidence](firmware/ram_overlay/auto_batch_validation.json). CI зарегистрирован, удалённый запуск не выполнялся.
- [ ] RAM Auto Batch: физический 5 минут без AIS, ≥15 минут с AIS, отсутствие sticky errno и нерастущая очередь, реальная речь/архив/USB; затем backup из SF DFU и только новый flash-кандидат с readback/cold boot. Старый flash не использовать.

- [ ] Для будущей flash-версии сохранять последнюю **валидную GPS-позицию WGS84** между выключениями: сначала проверить доступный штатный постоянный файловый раздел/бюджет записи, использовать атомарную запись отдельного компактного файла PMW, без изменения bootloader, U-Boot env, заводской калибровки или firmware-раздела. Не писать каждое GPS-сообщение: ограничить частоту записи и пропускать незначимые изменения, сохранить при штатной остановке; после внезапного отключения доступна последняя успешно сохранённая точка. При запуске и отсутствии свежего GPS показывать её как «Последняя известная GPS-позиция» (не свежий fix); свежий валидный GPS имеет приоритет, ручная точка остаётся отдельной явно отмеченной настройкой. Не восстанавливать старые COG/SOG/курс/время как свежие, без достоверного движения — север вверх, CPA/TCPA только с актуальными данными. Проверить холодный старт, пропажу/возврат GPS, повреждённый или отсутствующий файл и отказ записи без остановки RX; RAM-only тест не должен изменять flash.

- [x] Source-only: прямой эфир одного канала подписан на выбранную частоту, а не на все 24 PCM-потока. В 2 s paced HTTP 24-route fixture 735→49 LIVE_CURSOR, PCM 32 000 samples совпали, global ring 1024→0, CPU host 133→66 ms (один сравнительный прогон). Guard DMA 64 pages/250 ms age и честные GAP сохранены, принудительная 30 s ротация только realtime production удалена, backoff 600 ms. Host 199 tests без отказов (19 skips), отдельно новый HTTP test PASS, ARM QEMU 6 PASS, browser fixture обновлён на 24×640, но браузер недоступен. Физическая проверка открыта.
- [ ] Проверить реальный прямой эфир на 73 с AIS: нет циклического receiver_busy, причины gap в browser diagnostics; не поднимать защитный предел очереди ради звука. Реальная речь режется на 0,3–0,5 s: проверить непрерывный PCM без SQL, скорректировать hold/release отдельно от порогов и шумовой хвост, не смешивать реальные пропуски метрик с FM noise. Flash не писать до исправления и RAM-проверки.

- [x] FM SQL native ABI3 (source-only): удержание 600 ms, 30 ms attack прежний, ratio прежний, invalid RF/gap без удержания; marker конечного непрерывного шумового суффикса для playback до 480 ms, raw PCM неизменён. Диагностика open CH и причины закрытия; 202 host tests, 10 ARM, JS и Chromium 1280/360 PASS. [Документация](docs/SQL_REDESIGN.md).
- [ ] RAM-приёмка ABI3 + direct-live fix: записать непрерывную речь CH73, сравнить raw/live/trimmed PCM и соседний quiet, контролировать closes_noise/invalid/gap, CPU/queue с AIS, USB. Проверить сохранение позиции отдельно. Не записывать старый или непроверенный flash образ. AIS точный 180 s replay 18 CRC parity подтверждён; измерить актуальный эфир/decoder errors прежде изменения математики.

Актуализация: 2026-12-26. Рабочая ветка: `architecture-marine-profiles`. Это единый рабочий план; архитектурные документы остаются источником требований. Не менять main и номер релиза без согласования. Выполнять задачи самостоятельно в порядке зависимостей, коммитить небольшими проверяемыми порциями, исправлять красный CI до перехода дальше. Не ждать отдельного разрешения на очередной шаг в пределах согласованной архитектуры.

## Текущая очередь — Area06/30 Full Bench (26.12.2026)
- [x] 100 МГц / 30 маршрутов на полной RX-only плате, WNS +0,009 ns / WHS +0,021 ns. Восстановлен точный Area06 RTL из входного ZIP.
- [x] Сохранены согласованные изменения runtime, автозапуск/админка, журнал и очистка, IQ ZIP, SQL, прямой звук, диагностика DMA и восстановление, ручная позиция/WMM/AIS UTC. Исходники сопоставлены с точным выданным DFU. 76 host/46 ARM пакетных тестов и 100 официальных WMM, браузер 1280/360. Полная физическая проверка открыта.
- [ ] Физический 24h прогон текущего образа: голос, AIS, SQL, USB, очереди DMA и все recovery incidents. Прежняя 14h загрузка не была непрерывным RX. Подтвердить голос/CRC независимым приёмником.
- [ ] Выявить фактическую причину оставшихся DMA ENOBUFS и USB сбоев по новым диагностическим данным; не считать авто-восстановление устранением причины.
- [ ] Восстановить точный источник фактического Linux DMA-драйвера и C двух native DMA ELF для clean-board reproducible build; текущий RAM overlay воспроизводим только от закреплённого базового DFU.
- [ ] DSC/ASM, полная RF/чувствительность, долговременный архив, автоматизация NMEA gateway и расширенные навигационные поля — отдельные задачи. Flash только после успешной физической приёмки, по отдельной команде.
[Состояние и контрольные суммы](docs/AREA06_FULL_BENCH.md).

## История Standard 16/30 и полной платы Pluto

Действующая очередь и критерии: [сверка со всем ТЗ 0.4.0](docs/STANDARD16_ACCEPTANCE.md). Цифры 36/37 в исторических этапах ниже относятся к отдельному профилю 36, не к текущему пакету платы.

- [x] Отдельное ядро `3928103` прошло 100 МГц после трассировки: WNS +0,052 нс, WHS +0,041 нс, 0 нарушений, 0 непроложенных сетей; 15 443 LUT, 48 BRAM36, 61 DSP. Профиль 30, сохраняем 93 позиции каталога, заводской план 24+6.
- [x] Полный входной пакет платы `ed082e3`: тот же HDL, pinned ADI HDL, сборочный Tcl, ARM/Web на 30. Host 80 PASS; 47 DSP/стейджинг PASS, один Windows-only skip; Icarus elaboration и Tcl mocks PASS. Не запускали реальный full-board Vivado, kernel или CI.
- [x] Получить отчёт полной платы (Area06; исторические промежуточные этапы ниже): проверить 100 МГц, запас ресурсов с ADI, clock/CDC/skew, DRC, AXI/IRQ, непрерывность маршрутизации.
  - Первый прогон `ed082e3`: остановка до синтеза, `filemgmt 56-591` при создании `pmw_rx`. Добавлены оба `.vh` как Verilog Header до создания module reference. Отдельный статус Tcl устраняет ложный успех от `vivado.bat`. Offline Tcl regression PASS; повторный реальный Vivado прошёл синтез.
  - `b49fe4a` прошёл BD, синтез и opt_design, прямой HP0 устранил INBB-3. Placement отклонён UTLZ-1: 30 424/17 600 LUT, 133/80 DSP. Полная stock+PMW конфигурация не вмещается. В отчёте также обнаружен неисполненный foreach в Gray-pointer XDC.
  - Следующий согласованный вариант: RX-only, исключить штатные дублирующие RX/TX тракты, не менять RTL приёмника и его 30/100. Согласовать отключение TX с DT и штатной RX-калибровкой. Снять linked/opt hierarchical utilization даже при отказе placement; проверить реальные ограничения CDC.
  - RX-only overlay подготовлен: исключены старые DMA/фильтры и TDD, TX data связана с GND, AD9361 ADC/SPI оставлен. Tcl hooks до/после opt_design сохраняют отчёты и проверяют обе Gray-шины. Inert DT и host gate с проверкой 12,8 Мвыб/с, RX LO и TX LO powerdown. Локально 81 host PASS, reference 52 PASS/1 skip (Windows-only); 2 107 файлов ZIP сверены по hash; RTL/профиль побитно прежние. Vivado RX-only, физический CDC, RF и загрузка Linux не проверены; CI не запускали.
  - `50bf831` RX-only: BD/synth/link/opt завершились. LUT 20 446/17 600 (−9 978 от stock+PMW), DSP 67/80 (−66), BRAM36 42+14 RAMB18 = 49/60. Placement UTLZ-1: не хватает минимум 2 846 LUT плюс резерв. PMW 16 308 LUT (1 782 LUTRAM); AD9361 2 195; остальная обвязка 1 943. Следующий шаг — глубокая иерархия из готового checkpoint, точечное уменьшение памяти/сериализации без изменения математического профиля 30/100.
  - Исполняемые CDC hooks дошли до opt, но 22 предупреждения 18-515 при старте от Q-пинов. Переход на объекты FF согласно UG903; локальный тест обоих направлений/количества FF, глубокий hierarchy report. Повторный Vivado CDC и timing не подтверждены.
  - Area01 (30/100): глубокая разбивка RX-only: transport 4 203 LUT (IQ 1 332, PCM 1 159, serializer 876); front FIR 2 933; FFT 2 282; voice 3 174. В Standard добавлены packed PCM/IQ BRAM staging и metric FIFO с тем же handshake, packed ROM аудио из тех же 520 коэффициентов, 36-битный FIR MAC valid-cycle output и отключение повторной мощности в voice при активных общих метриках. Compact оставлен на прежних datapaths; профиль, коэффициенты и внешний ABI не изменены. Оценочно +6 BRAM36 (49→55), только Vivado подтвердит.
  - Icarus: 8 192 точных комплексных MAC, 6 000 точных dot/cross, 1 280 золотых PCM и 974 такта на 36 голосов; DMA 540 записей/6 страниц, 193 записи FIFO full/wrap, 133 510 PCM timestamp случаев. Verilator 5.032 + Python, 30 каналов @100 МГц: 3×800 кадров, 26 полных PMD1 страниц + неполные хвосты побитно совпали с `50bf831`; monitor 28 800 IQ / 13 824 PCM / 90 metrics точно совпал. Python independent reference проверил 39 386 записей в полных страницах. Новая физическая площадь и тайминг ещё не измерены.
  - Area01 `f91a5d4` (полная RX-only плата): BD/synth/link/opt завершились. LUT 17 958/17 600 (−2 488), DSP 47/80 (−20), BRAM36 48+14 RAMB18 = 55/60 (+6). Placement UTLZ-1: дефицит 358 LUT без резерва. PMW 13 820 LUT; FIR 2 928 (восемь быстрых MAC — 2 572 LUT/16 DSP), transport 2 514, voice 2 357, metrics 1 179. Implementation больше не сообщает 18-515; физический CDC/skew остаётся открытым.
  - Area02: аппаратные DSP48E1 MAC (2 на комплексный lane, тот же цикл PREG и 36-битный результат), точный адаптивный noise step без двух широких отрицаний, packed BRAM очередь job metadata аудио на том же pop edge. Сохранены 30/100, коэффициенты, профили, ядро API и форматы DMA. Цель не только 358 LUT, но резерв под размещение. Синтез, mapping и routing обязательны; +до 2 BRAM36 оценка, не измерение.
  - Area02 тесты: 8 192 точных комплексных MAC с DSP48E1 UNISIM, signed rails/stalls/reset; 733 точных метрик (36 starts, 36 stops, 17 gaps), 102 562 математических boundary cases; 1 280 PCM с потактовой сверкой/backpressure, 36 голосов за 974 такта. В обычной CI RTL suite используется переносимая модель; DSP48E1 ветка требует UNISIM. На момент RTL-тестов расход и setup/hold платы ещё не измерялись. Verilator 5.032 + Python 3×800 frames @100 МГц: против Area01 все 26 полных PMD1 страниц, неполные хвосты, monitor 28 800 IQ / 13 824 PCM / 90 metrics побитно совпали. Независимый Python oracle проверил 39 386 записей. 81 host PASS; 52 reference PASS, один Windows-only skip; GitHub Actions не запускали.
  - Area02 `9b864bd`: BD/synth/link/opt завершились, placement UTLZ-1. 22 607/17 600 LUT (+4 649 к Area01), 52 RAMB36 + 13 RAMB18 = 58,5/60 BRAM36-экв., 57/80 DSP. Входной FIR 2 928→1 578 LUT (сами hard MAC 2 572→16); собственная логика receiver_core 1 205→6 410 при прежнем числе FF/DSP, ADC FIFO 1 BRAM36→704 LUTRAM, память состояния shared_metrics 3 BRAM36→0, во frontend FIR +8 BRAM36. Это измеренные изменения mapping, а не установленная причинность.
  - Area03: восстановлены байт-в-байт Area01 `pmw_audio_fir_mac.sv` и `pmw_power_squelch.sv`, оставлен только уже проверенный явный DSP48E1 MAC и его тест из Area02. Профиль 30/100, коэффициенты, ARM и DMA не менялись. В ZIP отчётов добавлены доступные OOC synth logs/reports PMW для диагностики mapping. Повторить Vivado и сверить linked/opt, OOC, placement и при успехе route setup/hold/CDC. Площадь и частота Area03 пока не измерены.
  - Area03 локально: Icarus — 8 192 точных FIR MAC, 1 280 PCM с backpressure и 974 такта на 36 голосов, 733 метрики (36 starts / 36 ends / 17 gaps). Standard E2E smoke: 3×12 кадров, 30 routes / 100 МГц, IQ 72/360/0 точных отсчётов, подтверждён темп PCM. Tcl mock — диагностический отчёт RAM либо текст предупреждения без срыва сборки. PowerShell 7.4.22 mock — OOC PMW логи/отчёты и список runs в ZIP, DCP исключены, отсутствующий runs даёт текстовую заметку. Vivado и Windows целиком не запускались. Verilator 5.032 + Python 3×800 frames / 30 channels при 100 МГц: 26 полных PMD1 страниц, неполные хвосты и 28 800 IQ / 13 824 PCM / 90 metrics побитно совпали с Area01 f91a5d4; независимый Python oracle проверил 39 386 записей. 81 host PASS. GitHub Actions не запускали.
  - Area03 `6ef5c27`: BD/synth/link/opt завершились; placement отвергнут UTLZ-1: 21 873/17 600 LUT, 55 RAMB36 + 12 RAMB18 = 61/60 BRAM36-экв., 47/80 DSP. OOC ROM mapping впервые показал восемь копий 8192×16 входных FIR коэффициентов, пять LUT ROM и три ROM по четыре RAMB36. Сам FIR MAC аппаратный, но создание копий вызвало нерациональную раскладку памяти; ADC FIFO 704 LUTRAM вместо 1 BRAM. Это конкретное наблюдение; абсолютный вклад LUT ROM и новое размещение не измерены.
  - Area04: одна синхронная ROM 1024×128 из тех же 8192 Q15 коэффициентов, индекс {issue_tap,issue_group}, восемь 16-битных lanes на прежнем read edge. Прямая загрузка `fir_groups.mem` в Standard/512/8/16, custom scalar fallback, Compact неизменён. Canonical fir.mem, профиль и ABI не меняются. Оценка 4 BRAM36 вместо 12 BRAM36 + 5 LUT-копий; FIFO storage с ram_style=block (без изменения CDC). Фактический результат и 100 МГц требуют Vivado. Диагностика RAM с -include_lutram, ZIP basename = каталог распаковки.
  - Area04 локально: Icarus — все 8 192 коэффициента, 1 024 synchronous ROM reads, 64 signed FIR groups побитно и потактово совпали в трёх трактах (scalar, canonical packed, custom scalar packed). ADC FIFO depth 16 и реальная depth 1024: order, wraps, stable/backpressure, overflow, reset; receiver CDC sticky fault и epoch restart PASS. 84 host tests PASS, включая ZIP basename/launch и guarded RAM diagnostics. Standard Icarus smoke 3×12 PASS. Verilator 5.032 + Python 3×800 frames / 30 channels при 100 МГц: 26 полных страниц PMD1, неполные хвосты, monitor 28 800 IQ / 13 824 PCM / 90 metrics побитно совпали с Area03. Independent Python oracle проверил 39 386 records. 52 reference PASS / 1 Windows-only skip; CI не запускали.
  - Area04 `c6bb0ea`: полная RX-only плата впервые полностью трассировалась. После opt: 14 095 LUT, 52 RAMB36 + 14 RAMB18 = 59 BRAM36; routed 13 218/17 600 LUT (75,1%), 59/60 BRAM36, 47/80 DSP, 28 158/28 158 nets routed, 0 errors. FIR 278 LUT после opt (20 BRAM включая 16 ring), PMW всего 9 957 LUT. 100 МГц clk_fpga_0 WNS −1,509 нс / 828 setup failures; global WNS −3,436 нс / 845 failures; WHS +0,019 нс, WPWS +0,264. Gray bus skew actual 1,110/1,127 нс при limit 10. DRC без ошибок, но warning/advisory сохраняются. No_clock и unconstrained_internal_endpoints = 0; отдельные 16 входов/8 выходов без I/O delays и CDC критические reset/fault требуют review. Bit gate корректно отказал; прошивку не генерировать.
  - Area05: устранить конкретный setup path reset_pipe (fanout 2 034) → metrics tag_delta CE (fanout 378): unreset payload stages независимы от reset, valid pipe и commit по-прежнему сбрасываются. Устранить опасные CDC-7/10/11: один локально отпускаемый ADC reset для FIFO и reverse fault, fresh reset token request/ack вместо асинхронно сбрасываемых hold count/ack, sticky registered fault на входе ADC синхронизации. Только конкретные проверенные первые CDC ступени D и intentional ADC hold_sync PRE имеют scoped exceptions; Gray bounds/skew сохранены, без clock group. Нужен новый routed report: реальное попадание в 100 МГц, hold, CDC, DRC, I/O delays и запас BRAM. Математика и 30 каналов неизменны.
  - Area05 локально: Icarus — 733 метрики, 36 starts/36 ends/17 gaps, reset/fault parity; 329 aligned power input samples; fresh token после остановки ADC и быстрого start/stop, FIFO/receiver CDC recovery PASS; 3×12 Icarus smoke PASS. Verilator 5.032 + Python 3×800 frames / 30 channels при 100 МГц: 26 полных PMD1 страниц, хвосты, monitor 28 800 IQ / 13 824 PCM / 90 metrics побитно совпали с Area04; независимый Python oracle 39 386 records. 85 host PASS, включая Tcl mock точных исключений и fail-closed wrong clock/driver/ASYNC_REG. GitHub Actions не запускали; timing физический не измерен.
- [ ] После проверки платы: получить .bit, согласовать DT/драйвер/ядро/ARM, собрать FIT/FRM с лимитом раздела и проверенным откатом.
- [ ] Стенд Pluto: реальный I/Q и DMA, смена эпохи, RTL/модель и веб под нагрузкой. До выпуска — RF, локальные AIS/DSC, голос/архив, 24 ч автономности и recovery. 36, Compact и off-grid не подменяют текущий профиль.

## 0. Исходная точка и критерии статуса
- [x] Кандидатный частотный план: 93 физических частоты, включая обе стороны дуплекса: 87 NFM + 6 цифровых маршрутов; не нормативно верифицирован.
- [x] PFB, FIR/FFT fixed-point, выбранные бины, FM, шумоподавитель, PCM 16 кГц, цифровые IQ24+24; функциональные RTL-тесты.
- [x] DMA32 для диагностики, PMW2 компактный транспорт, PMD1 страницы 8192 байта, Python-декодеры и нативный C-распаковщик.
- [x] Полное ядро `pmw_receiver_dma`, генератор конфигураций, сценарии Vivado, elaboration Standard и Compact в Icarus.
- [x] Прототип автономного сервиса Pluto: архив SQLite, pre-roll, события, WAV, браузер, отдельный машинный HTTP, durable cursor, desktop inbox.
- [x] CI [47561648625](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47561648625): Linux/Windows, native extractor, RTL; [47549638248](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47549638248): elaboration обеих конфигураций.
- [x] Контракт интеграции ADI/DMA: [installation/05_ADI_DMA_INTEGRATION.md](installation/05_ADI_DMA_INTEGRATION.md).
- [ ] **Не выполнены на полной плате:** Vivado place/route и физический CDC signoff, физический DMA, загрузочный образ FIT, работа на Pluto, AIS/DSC декодеры, production storage, готовая прошивка. Не маркировать эти этапы PASS по результатам симуляции.
Статусы: checkbox означает выполненный конкретный критерий; код без тестов — реализован, но не закрыт; отдельные статусы simulation / elaboration / synth / routed / hardware. Для каждого закрытия сохранять commit, CI run, команду, результаты и ограничения. Отрицательный результат аппаратного испытания тоже фиксировать.

## P0. Универсальные рабочие планы (новое согласованное требование)
- [ ] Единый построитель списка/формул сетки, 1..36 активных физических частот в Standard, произвольная смесь голосовых/цифровых; отчёт причин отказа и ресурсных ограничений.
- [ ] Сохранить полный каталог из 93 частот (87 voice + 6 digital) на ARM; заводской Standard/30 выбирает 30 из него, Standard/36 остаётся отдельным профилем. Нормативная проверка отдельно.
- [ ] Общие метрики всех маршрутов до разделения PCM/IQ, единые route IDs и plan ID, безопасная смена эпохи.
- [ ] Проверка крайних распределений 30/0 и 0/30 для текущей платы (36/0 и 0/36 для отдельного профиля), фактического бюджета FPGA/DMA/ARM, off-grid DDC или finer-grid; не обещать поддержку без проверки.
- [ ] Активация только при совпадении плана с подтверждённым capability manifest и конфигурацией FPGA. См. docs/UNIVERSAL_PLANS.md.
- [ ] Исторические числа 90/3 ниже относятся к прежней конфигурации и подлежат обновлению при миграции RTL.

## P0. Ближайший этап — CDC, полноценная проверка и ресурсы FPGA
### 1. ADC CDC и управление эпохой
- [x] Создать асинхронный FIFO для 32-битных комплексных отсчётов; Gray pointers, синхронизация минимум двумя FF, безопасные full/empty, RAM dual clock; исключить прямой перенос многобитных шин. Functional simulation: commit 4ffcefa, CI 47565198034 (PASS); physical CDC signoff remains open.
- [ ] Определить формат ADC: signed I16 в младших битах, Q16 в старших, подтверждённое расширение знака AD936x, валидность пары I/Q. Не терять отсчёты при переходе из домена ADC в 100 МГц.
- [ ] Синхронное снятие reset отдельно в каждом домене; согласованный старт после настройки DMA, запрет приёма до готовности; sticky overflow и явная инвалидация эпохи; CDC статуса и счётчиков безопасным способом.
- [ ] Выбрать глубину FIFO из измеренного burst/stall budget; не обещать бесконечное поглощение остановок.
- [ ] TB: разные частоты/фазы, независимые паузы, wraparound, full/empty, сброс в работе, длительный поток, намеренное переполнение; scoreboard без дубликатов, потерь и перестановок. Проверить RTL CI и CDC constraints/report_cdc в Vivado.
### 2. Полный datapath и корректность ошибок
- [ ] Сквозной TB ADC→PFB→voice/digital→PMW2→PMD1→Python, Standard, 36 активных маршрутов, >500 PFB кадров (измерения), желательно несколько десятков блоков на канал, реальные интервалы 2000 тактов при 100 МГц, случайные stalls; сравнить PCM/IQ/metrics с эталоном и последовательность/CRC событий.
- [ ] Проверить готовность PCM/IQ, очередь 128 метрик при одновременных измерениях 36 активных каналов, FIFO overflow, reset/gap, отсутствие мёртвых блокировок и starvation.
- [ ] При ошибке timestamp не допускать тихого принятия данных с искусственным ordinal: sticky fault, инвалидация страницы/эпохи и явный GAP на стороне сервиса. Проверить границы PCM floor(index*25/8)*hop, IQ index*hop, порядок метрик и водяные знаки.
- [ ] PMD1: тест размера 8192, пропуск/повтор страницы, неполное чтение, пересечение PMW2 записи через границу, fault до/после trailer, остановка без следующей страницы. Добавить независимый статус fault, контролируемый final drain; согласовать версионированный формат partial/padding/valid length, не нарушать текущий PMD1.
- [ ] Проверить генерацию DIGITAL_MASK/DIGITAL_IDS (AIS/DSC) и audio.mem по частотному плану; проверять активную ёмкость по профилю (30 для первой платы) и соответствие route IDs в FPGA и ARM, неподдерживаемые mode явно отклонять.
### 3. Синтез и оптимизация (критический gate)
- [ ] Зафиксировать Vivado, part XC7Z010CLG225-1, версии исходников и команды. Запустить `prepare_channelizer.py` / `synth_receiver.tcl` для Standard 04. Compact отдельно после согласования. Сначала standalone, затем полная плата.
- [ ] Сохранить synth/route LUT, FF, DSP48, BRAM, WNS/TNS, hold slack, clocks/CDC/DRC; проверить 100 МГц и ресурсный резерв под ADI IP. Реальная ёмкость/свободные ресурсы определяются отчётом и ревизией платы, не расчётной таблицей.
- [ ] Устранить потенциально дорогие асинхронные широкие массивы: PCM/IQ block collector (512/1536 бит), многопортовый audio FIR MAC history, metric FIFO, FFT banks. При необходимости word-oriented BRAM, синхронное чтение, banking, pipeline arbitration, компактные route lookup. Проверять bit-exact и throughput после каждой оптимизации.
- [ ] Проверить FIR/FFT расписание, DSP48 mapping, масштабирование/округление, saturation, CORDIC малых амплитуд, low-pass речи (300–3000 Гц как целевая полоса; подтвердить требования и частотный отклик), near/far и squelch. Не уменьшать фильтр/число морских каналов без воспроизводимой оценки и явного изменения требований.
- [ ] Standard: 12.8 MS/s, FFT512/hop256, LO159.025 MHz, 25 kHz, 16 taps/phase, Kaiser beta8 cutoff10.5 kHz; Compact: 6.4 MS/s FFT256/hop128, экспериментальный. Оба 50 kS/s/bin. Не включать автоматический переход профиля; Compact только после RF-проверки.

## P0. Интеграция ADALM-Pluto и физический DMA
### 4. Воспроизводимая upstream база
- [ ] Определить аппаратную ревизию оригинального Pluto 2018, AD9363, XC7Z010, фактическое число доступных ARM/RX, RAM; подтвердить расширенное тюнингование (сообщалось 70 МГц) без предположений о полосе/чувствительности.
- [ ] Зафиксировать официальный release plutosdr-fw, HDL/Linux/Buildroot submodule SHA и требуемый Vivado; собрать неизменённый upstream, сохранить recovery image/настройки. Источники и шаги в installation, без вымышленных бинарников.
- [ ] Добавить отдельную интеграционную папку, patch/Tcl/DT с воспроизводимым применением; не смешивать версии. Сохранить AD936x control/SPI, штатные ограничения, recovery, RX-only, не включать передачу.
### 5. PL и AXI_DMAC
- [ ] Подключить ADC CDC, receiver DMA top и ADI AXI_DMAC stream-to-memory 64 бит. Проверить в закреплённой версии IP TLAST, размер/остаток transfer, адреса/IRQ, AXI clocks/reset; выбрать непротиворечивые адреса из дизайна. Штатный IIO raw path сохранять до валидации, если ресурсы позволяют.
- [ ] AXI-Lite регистры: version/build/profile ID, capabilities, reset/start/stop, sticky faults, FIFO levels/high water, ADC drops, transport errors, page count/sequence, epoch/status. Read-only diagnostics; безопасные команды и согласованный сброс. Описать ABI и DT.
- [ ] Проверка синтетического счётчика через реальный DMAC без RF: ordered pages, stalls, partial DMA, IRQ, overflow, stop/restart; затем реальный ADC. Не скрывать faults.
### 6. Linux DMAengine и ARM
- [ ] Создать platform driver/client для закреплённого Linux: DMAengine, coherent buffers, single owner, blocking read/poll, partial userspace reads, cancellation, timeout, proper probe/remove/error unwinding. Не использовать /dev/mem и не выдавать произвольную физическую память.
- [ ] Начальный ring 256×8192 = 2 MiB (расчётно ~0.43 s), изменить по измерениям. Не перезаписывать непрочитанные страницы; остановка/явная ошибка при исчерпании ring; проверить fault даже если новых страниц нет.
- [ ] Arm buffers → release reset → start; stop → terminate/synchronize → free; повторное открытие начинает новую согласованную эпоху, проверка версии firmware/profile. Согласовать циклический/descriptor DMA с реальными возможностями DMAC.
- [ ] Cross-compile `arm/pmw_dma_extract.c` и драйвер совместимым toolchain, тесты на целевом ARM, supervisor без скрытых ошибок pipeline. Прямой вход `--input-format dma_pages`; C extractor как альтернативный проверенный этап.
- [ ] Замер CPU/RAM/DDR, DMA IRQ/page rate, задержка, throughput, USB/Ethernet, потеря при нагрузке; номинал PMW2 4.863 MB/s, PMD1 ~4.877 MB/s расчётно; диагностический DMA32 сохранить. Тест > номинала и длительная работа с архивом/HTTP. При перегрузке пакетная/native обработка, не переносить AIS/DSC на ПК без согласования.

## P0. Автономный сервис Pluto (производственная готовность)
### 7. Надёжность и архив
- [ ] Измерить Python на целевой платформе; пакетная обработка PCM/IQ/metrics 10–100 мс, оптимизировать per-sample dispatch, lock/SQLite transactions; при необходимости нативный демон при сохранении протокола. Не считать C extractor заменой всего Python.
- [ ] Отделить ingest от медленного диска/HTTP ограниченными очередями; явный GAP и счётчики при перегрузке. Ошибка DMA/adapter завершает события как gap/incomplete, не как обычный shutdown; тест потери хвоста и нескольких каналов.
- [ ] Перейти от логической record quota к bounded archive: eviction завершённых сегментов, лимит активного события, физический размер SQLite/WAL, free-space reserve, checkpoint/vacuum стратегия, power loss, read-only/full disk, USB storage disconnect. Не писать автоматически во внутреннюю flash; writable external storage явно задан.
- [ ] Проверить pre-roll 1s, hang 0.5s, attack 30ms, адаптацию шума на реальных данных, split 60s, корректные sample indices и timestamps, replay/WAV incomplete flags, retention/expired cursor и архивную UUID. UTC/синхронизация отдельно, не подменять RF время временем обработки.
- [ ] Исследовать диагностические исключения HTTP/SQLite в зелёном CI, lifecycle потоков и graceful shutdown (включая blocked FIFO), bounded request workers, slow clients, отказ внешнего ПК. Тест длительной работы и restart/power cut.
### 8. Локальные цифровые декодеры (обязательны на Pluto)
- [ ] AIS1 161.975 MHz и AIS2 162.025 MHz параллельно, GMSK 9600, timing/carrier recovery, NRZI/HDLC, unstuff, FCS, parse raw payload, AIVDM export; independent golden vectors, corrupt/offset/noise/near-far/overlap/gap.
- [ ] DSC70 156.525 MHz FSK 1200, синхронизация, 10-bit symbols, time diversity, error check, MMSI, category distress/urgency/safety/routine, position/time когда передано, оригинальные символы; independent valid/invalid vectors. Не выдавать неподтверждённое событие за тревогу.
- [ ] Сохранять локально валидированные DATA в PMW1, raw+parsed+integrity+source timestamps; invalid frames только bounded diagnostics; decoding не зависит от голосового squelch. Определить IQ scaling. UI AIS targets/DSC log, счётчики/статус декодера, replay и машинный поток.
- [ ] Приёмник RX-only, не сертифицированное GMDSS/navigation equipment. Проверить локальный CPU budget; перенос узких bottlenecks в FPGA при необходимости после измерений.
### 9. Web, конфигурация и безопасность
- [ ] Сохранить независимые human UI :8090 и machine :8091, pins/reorder, last RX seconds/minutes, ручное прослушивание и автоматическая очередь следующих активных каналов, replay/download, громкость/stop; тест нескольких одновременных сообщений, queue overflow и reconnect без смешения событий.
- [ ] Health: profile/build/boot/archive IDs, sync state, signal/noise, last reception, DMA/CDC/decoder errors, storage/RAM/CPU, counters. Настройки frequency/profile, squelch, recording только после валидации и явной команды оператора; не прерывать Marine неявно.
- [ ] Loopback по умолчанию; auth/authorization, TLS или доверенный аутентифицированный gateway до открытия в сеть. Ограничения соединений/размера запроса, защиты от CSRF для control, bounded resources, журнал ошибок. Без CDN.
### 10. Buildroot и install/recovery
- [ ] Собрать board firmware с pinned dependencies, kernel driver/DT/bitstream, daemon/runtime, static UI, конфигурацией, init/autostart/stop/restart, log rotation и watchdog без бесконечной маскировки ошибок. Проверить RAM/flash budget.
- [ ] Отдельный каталог installation: точные официальные ссылки, SHA/версия, Linux/Windows инструкции, SSH, backup, DFU/recovery, команды build/install/verify/rollback; проверка соответствия board ID.
- [ ] Артефакты только после успешной сборки: checksums, manifest, release notes, known limitations, тестовый протокол. Никакой вымышленной ссылки на PMW firmware. Не прошивать чужое устройство автоматически.
### 11. RF и итоговая приёмка первой версии
- [ ] Проверить кандидатов частотного плана по доступным публичным таблицам, обе duplex legs, AIS/DSC, региональные/переходные назначения и отдельные широкополосные VDES/ASM режимы; отметить неопределённости. Не выдавать таблицу за нормативно подтверждённую без проверки.
- [ ] Реальный RF на 156–162.05 MHz: вход за пределами штатной спецификации AD9363, чувствительность, gain/AGC, LO offset, DC/image, usable bandwidth, edge alias, перегрузка, adjacent near/far, динамический диапазон, температура/питание. Никакого обещания покрытия без измерений.
- [ ] Непрерывный тест всех маршрутов и локального архива/декодеров, одновременные voice/AIS/DSC, многоклиентский HTTP, disconnect PC, reboot, длительность/допустимые потери задать до испытаний, сохранить сырые результаты. Standard — базовый, Compact — экспериментальный.
- [ ] Gate первой устанавливаемой версии: pinned build + routed timing/resources + hardware DMA/CDC + RF + автономный сервис/локальные AIS/DSC + recovery проверены. Если железо/инструменты недоступны, честно указать блокер, не обозначать готовность.

## P1. Общий интерфейс Pluto и опциональный Windows/Linux клиент
- [ ] **Auto listening:** first new transmission live, overlapping transmissions queued by event identity/start order and replayed from beginning, exactly 2 s pause after audible end, channel label/frequency/source/live-or-delayed/queue/countdown display, no duplicate playback; test overlapping and still-growing events, arrival during pause, reconnect and archive expiry. See desktop architecture automatic listening section.
- [ ] **Listening-first gate:** ручное прослушивание всех голосовых частот, автоочередь одновременных сообщений без смешивания, pin/order, активность/метрики, громкость/mute/stop/skip/replay/seek, независимая запись, live/queued/archive distinction, loss counters, bench PCM/WAV, проверка Windows/Linux и аппаратный стенд. ASR/перевод отложены до аппаратной проверки. См. [Listening-first milestone](docs/DESKTOP_SITUATION_CENTER.md#listening-first-milestone-current-priority).
- [ ] Первый рабочий UI commit 2c08f58: Marine 20/50/30 и Geek (8 общих панелей), move/resize/hide/collapse, localStorage, JSON import/export, mobile CSS. Проверить CI и браузерные взаимодействия; остаются named presets, Marine splitters, keyboard resize, real PMW1 events/audio. Спектр/DSC — честные placeholders.
- [ ] Два режима Marine/Geek: переключение без остановки ingestion/аудио; свободно перемещаемые и масштабируемые виджеты, независимое сохранение раскладок, presets, import/export, адаптация к экрану, общая модель данных. Подробности: [DESKTOP_SITUATION_CENTER.md](docs/DESKTOP_SITUATION_CENTER.md#two-workspace-modes-marine-and-geek).
- [ ] Dedicated machine stream PMW1: binary replay/live, bounded batches, cursor expiry 410, archive identity change 409, reconnection; no client ACK pins archive; медленный ПК не мешает Pluto. Host synthetic target >=6 MB/s, не обещание железа.
- [ ] Durable inbox: atomic record+cursor, дедуп device/boot/event/sequence, explicit losses, quota/physical disk, checkpoints downstream, restart/resume, несколько независимых Pluto. Проверить задержки, разрыв/дубликаты/expired/archive reset.
- [ ] Event assembler с partial/gap статусами; **после аппаратной и стендовой приёмки** очередь ASR с ограничением CPU/GPU, pluggable local model (Whisper-compatible) и опциональный внешний provider только явно настроенный; partial/final transcript, language/confidence, оригинал и перевод раздельно, сохранение audio link, backpressure и loss logs.
- [ ] AIS/DSC ingestion: raw+parsed, independent parse на ПК, merge AIS static/dynamic MMSI/freshness/source, dedup multi-receiver, хранение DSC calls. Не придумывать соответствие голоса MMSI.
- [ ] Ситуационный экран: горизонтальный desktop/landscape tablet, три зоны примерно 20/50/30 (каналы/прослушивание, карта AIS, хронологический журнал voice/DSC/AIS); adjustable splitters, независимая прокрутка, persistence, portrait/smartphone stacked/tabbed. Общий status bar. Own vessel distinct symbol без постоянного текста OWN SHIP; при отсутствии реальной позиции не рисовать вымышленные данные. Карты offline-capable, CPA/TCPA только с валидной навигацией, явные неопределённости.
- [ ] Сохранить pin/order/audio selection, keyboard/touch, тесты Windows/Linux и tablet/phone, startup packages, configuration/recovery, end-to-end demo явно помечен synthetic. Desktop ASR не блокирует первую автономную прошивку.

## P2. Расширения после базовой приёмки
- [ ] Marine+ 25.6 MS/s FFT1024/hop512 LO153.2 MHz только после resource/RF validation; не смешивать с работающим Standard.
- [ ] Custom explicit retune (300/406/433/460 MHz и др.) вместо Marine на одном LO, пользовательские частоты/полосы/модуляции, bounded off-grid DDC, wideband VDES отдельный тракт. Не обещать одновременные далёкие диапазоны.
- [ ] Multi-RX aggregation нескольких физических приёмников, time/source identity, loss isolation. Не предполагать второй RX на старом Pluto.
- [ ] Расширение decoding, Signal K, настройки и долгосрочная аналитика после проверки базовой архитектуры.

## Правила каждого прохода
1. Прочитать актуальный TODO, git tree/HEAD, профильные исходники и CI. Не повторять выполненные задачи.
2. Перед созданием/переименованием любого RTL/TB идентификатора проверить `fpga/systemverilog_keywords.txt` и `AGENTS.md`; без escaped names.
3. Реализовать цельный небольшой шаг и тест (позитив/негатив/граничный), зарегистрировать его в CI; не считать тестированием простое наличие файла. Коммитить в рабочую ветку.
4. Команды: `python -m unittest discover -s tests -v`; `python -m pip install -r fpga/reference/requirements.txt`; `python -m unittest discover -s fpga/reference -v`; `python fpga/testbench/run.py`. Native CI должен реально компилировать C, не молча skip; hardware tests отдельны.
5. Проверить завершившийся CI и точные логи новых тестов; если run pending, отметить pending и проверить в следующем проходе. При ошибке исправить и перепроверить. Не подменять Vivado/ARM/RF симуляцией.
6. Обновить checkbox, доказательство, известные ограничения и следующий конкретный шаг. Не менять main, согласованные функциональные требования и версию релиза без разрешения. Если нет hardware/Vivado, делать независимые задачи и сохранять список блокеров.

- [ ] Desktop archive projection, PMW1 events/WAV HTTP API, shared player and optional reconnecting machine feed implemented in 5075a8a / 5d2f9b8 / 26e993e; verify new tests, browser behavior, improve projection read budgets and bounded retention.

- [x] AutoQueue timing, overlap, overflow and growing PCM API tested on Windows/Linux: CI 47703302892 (57 app + 38 DSP tests, RTL PASS). Browser audio output not measured.
- [ ] Synthetic audio bench (pmw.audio_bench), manual frequency listening and persistent pins implemented; verify CI and actual browser audio; test reception activity, pin reorder, replay and reconnect. Bench uses separate inbox; never mix synthetic and live data.

- [x] Audio bench byte-exact PCM, channel activity and archive navigation tests PASS Windows/Linux in CI 47707705766 (60 app + 38 DSP tests; RTL pending at inspection).
- [ ] Marine adjustable splitters and independent persisted widths, Geek named presets, archive play/pause and progress implemented (3db4370, de82eb3, fa34803); verify current CI and browser layout interactions.

- [ ] Autonomous Pluto workspace: shared Marine/Geek UI served directly by receiver HTTP, LocalArchive reads existing ring, no inbox duplication; local cursor, explicit eviction warning, history and PCM API. Test CI, ARM memory/CPU/HTTP load, physical storage quota, trusted USB binding and deployment. Browser owns presentation and audio; ASR deferred.

- [x] Local receiver ring UI and indexed starts: CI 47708692303, Windows/Linux 61 app + 38 DSP, RTL PASS.
- [x] Bounded PCM suffix and corrupt sequence tests: Linux CI 47757121760 PASS; subsequent Windows/Linux CI 47757343183 PASS.
- [ ] Physical storage guard, cached telemetry and Geek resource display; new tests and read-only probe tools/pluto_ui_probe.py; installation/06_AUTONOMOUS_UI_BENCH.md. Strict filesystem total quota and actual Pluto measurements remain open.

**Следующий конкретный шаг:** интеграция HDL/Device Tree и проверка Vivado; параллельно тестирование runtime/UI на ARM. См. актуальную очередь P0 ниже. ASR отложен.

- [x] Buildroot external PMW runtime, Python 3.11.5, SQLite and zlib: Kconfig and standalone cross-build verified. Board boot and FIT/FRM remain open.

- [x] Standalone ARM userspace cross-build PASS, CI 47762362153; compressed 16793621 bytes, remaining 14663659 bytes in nominal 30 MiB partition. Board post-build omitted; final FIT/FRM not validated.
- [x] AXI-Lite, reset CDC, controlled receiver start/fault/restart/stop: CI 47767914846 PASS. DMA ring MMIO driver ARM object compile: CI 47767278136 PASS. Neither constitutes hardware signoff.

## P0 — актуальная очередь после контрольной точки 2026-12-07

Подтверждённые результаты:
- [x] ARM rootfs size probe: 16,793,621 bytes compressed; 14,663,659 bytes theoretical remainder of 30 MiB partition. CI [47762362153](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47762362153). No ADI post-build, no boot test.
- [x] Kernel object ARM EABI5: [47767278136](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47767278136); Kbuild + ARMv7-A. Full linked kernel still pending.
- [x] RTL full regression including AXI-Lite, reset CDC, controlled receiver functional scenario and Windows/Linux: [47767914846](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47767914846). Test sample order, fault and restart; not physical timing.

### A. Ближайшая интеграция (в порядке зависимостей)
- [x] Pin ADI HDL, identify raw ADC I/Q tap, HP0 candidate; create profile wrapper and draft Tcl extension (573dbb2, cda86f0). See firmware/ADI_HDL_INTEGRATION.md.
- [ ] Verify module reference elaboration for generated Standard/Compact profiles; explicit AXI interface metadata/address aperture, memory files, reset polarity, pin widths. Add automated source preparation script checking exact upstream SHA and clean tree; no edits to user's checkout outside dedicated integration copy.
- [ ] Profile fingerprint implemented (a35f13c, ea27a1f), regression added (f47a602), wrapper elaboration added (a9d47a9); Windows/Linux fingerprint tests PASS CI 47770916460; LF normalization cae9e78 and test 2f8911d pending CI. Compare digest artifacts across OS, export same value to DT/runtime and test mismatch refusal.
- [ ] Review ADC pair validity and AD9361 reset/clock loss, FIFO Gray constraints, AXIS valid withdrawal on abort and DMAC reset/terminate sequencing; simulate fault during stalled transfer and pending page, then physical CDC report.
- [ ] Run Vivado 2022.2 standalone Standard/Compact then stock+PMW BD validate, synth/place/route; inspect actual LUT/FF/BRAM/DSP and timing. If exceeds XC7Z010, quantify and optimize; preserve stock RX when feasible. No fabricated utilization.
- [x] Clean Standard 16/30 board run with `e435879`: module/reference and board synthesis passed. Implementation stopped at INBB-3: the HP0 helper opened the PS side without a DMA master; switched to direct HP0 and explicit DDR mapping, covered by offline Tcl tests. Clean place/route rerun pending.
- [ ] Verify candidate 0x43c10000 control / 0x7c450000 DMA / PS-10 IRQ against generated map and DT; derive IRQ number from validated hardware. Check AXIS DMAC source width 64, TLAST/residue handling and reset; no stock channel rebinding.
- [ ] Generate DT fragment initially disabled; exact compatible/dmas/dma-names/reg/profile; add driver Kconfig/Makefile, full linked ARM kernel and dtc checks. Keep bench property opt-in until board verification.
- [ ] Verify DMA lifetime, terminate failures, callback ordering, read/poll/cancellation, stop under blocked read, no stale descriptor on reopen, partial pages and fault propagation. Synthetic counter >256 pages, repeated open/close, stalls/overflow/short pages; measure IRQ and throughput.

### B. Автономное ПО и загрузочный образ
- [ ] Run target Python imports and SQLite WAL test on ARM (QEMU or Pluto); verify exact launcher CLI health endpoint, real storage and clean shutdown. Reject output inside PMW source tree; no recursive local source rsync.
- [ ] Restore ADI board post-build and generated legal/versions assets without fabricated licensing; preserve recovery and network configuration. Measure stock vs PMW rootfs and full FIT/FRM including kernel/FPGA; enforce partition limit with margin. No flash until verified.
- [ ] External storage: quota/WAL/reserve, fault when USB disconnects; quantify CPU/RSS and per-sample dispatch, optimize bounded ingestion/native code if needed. No writes to flash by default.
- [ ] Local Marine/Geek browser tests: pins sorted by latest RX, unpin/reorder, splitters/presets, playback previous/next, empty channel clears audio, auto overlap 2s pause, current active listening, expiry/gap and reconnect. Real headless browser + bench audio; no ASR.
- [ ] AIS/DSC local decode with independent vectors, FCS/error rejection, raw + parsed events and local UI; retain six digital routes, do not claim decoded ASM/AMRD without implementation.
- [ ] Hardware acceptance: early Pluto revision, out-of-spec VHF sensitivity, near/far, all 30 Standard routes simultaneously on the first board profile, external archive, browser and machine stream, reboot/recovery; save raw evidence and duration. ASR/translation only after listening/hardware gate.

### Блокеры и правила
Vivado and physical Pluto unavailable in current environment; CI compilation and RTL are not board tests. No flashable firmware, no version bump, main untouched. Every small commit gets verified in CI; failed or pending checks explicitly recorded. Current next task: check fingerprint and wrapper CI, then make pinned HDL source preparation reproducible, resolve actual BD addresses and compile full kernel.

- [ ] Pinned HDL staging export e79ded8, fixture regression test_hdl_staging.py added; validate CI, real pinned tree export, then install BD hook and Vivado sources. Export alone does not apply hook or build FPGA.
- [ ] CI 47770916460 logs show sqlite3.OperationalError unable to open database file and Windows connection abort despite green application tests; reproduce and fix HTTP worker lifecycle, add regression and assert clean shutdown.

### External Vivado exchange (agreed workflow)
- [ ] Standalone Standard/Compact input ZIP generator, Windows/Linux launchers and manifest tests added; verify CI and download artifact. User runs Vivado 2022.2 on separate PC and returns one RESULT ZIP per run, even on failure. No board bitstream yet.
- [ ] Test launchers with mock Vivado success/failure, Linux input hash verification, result manifest validator, report parsing; verify actual external run and hold/setup/DRC before accepting.
- [ ] Extend same exchange to pinned full ADI board HDL after standalone resource gate. Include source revision, profile, logs, timing/CDC/utilization, address map, bitstream only after validated board build. Update tests/TODO at each step.

### Vivado exchange checkpoint
- [x] Standard/Compact input ZIPs and Windows/Linux reference tests PASS, CI [47772417008](https://github.com/vas3278/Pluto-Marine-Watch/actions/runs/47772417008#artifacts). RTL pending at inspection.
- [ ] Result inspector 74b510e, UTF-8 logs 4625f81, synthetic result fixtures 69aa8b5 and Linux launcher success/failure regression 91d8c97 added; verify new CI. No hardware signoff inferred from exit code or presence of reports.
- [ ] Linux input hash verification, Windows mock launcher test, output artifact checksums, robust report formats/DRC/clock coverage review, actual Vivado execution and board-stage exchange remain open. Next: verify current CI, finalize validated input archive and review first external Standard RESULT ZIP.

### Vivado exchange — launcher integrity checkpoint
- [ ] Portable INPUT_SHA256SUMS (4afb557), Linux checksum gate (c768793), Windows error archive on tamper (71b988e), Windows/Linux launcher regression (aa96e53), updated instructions (b6e7ea0). Verify CI success/failure/tamper logs before selecting first input artifact. CI 47773408630 for previous result inspector was queued at inspection; recheck.
- [ ] Verify fresh input artifact from latest tested commit, actual external Vivado run, returned result report review. No hardware signoff yet.

## CI storage housekeeping (2026-12-08)
- Inventory: 225 artifacts, 14,183,951 bytes total; Git repository reported 1665 KiB. Preserve Git history and milestone evidence.
- [ ] Retention policy implemented (15af844, 4cd89a72, 50c04f5): runtime/config 7 days, Vivado input/reports and ARM size reports 90 days; upload runtime only on Linux while both OS still test packaging; cancel superseded CI; narrow Buildroot paths to relevant inputs. Regression added; verify CI and monitor retention.
- [ ] Existing artifact/cache deletion requires repository administrator via GitHub UI/CLI; connector cannot delete them. Keep latest validated input archives, milestone reports and all externally used manifests; no existing artifacts deleted in this pass. Cache inventory unavailable through connector.

## Temporary manual CI mode
User requested manual-only build/test workflows across accessible repositories. PMW ci.yml, buildroot.yml and kernel.yml converted to workflow_dispatch; hardware-feasibility already manual. Keep tests and documented acceptance criteria; run manually at logical milestones and before releases. Restore automatic triggers by reverting the CI trigger commits when requested. Existing runs are not explicitly cancelled; branch-specific workflows may need default-branch registration for GitHub's manual UI.

## CI regression follow-up (2026-12-19)
- [ ] Align retention regression with approved manual-only triggers; retain artifact and cancellation checks. Prior failure: run 48103416661.
- [ ] Windows Vivado launcher: capture native version/exit status explicitly and expose archived diagnostics on test failure; preserve tamper rejection. Prior failure: run 48065200475. Root cause not yet confirmed; fresh Windows/Linux CI required before PASS.

- [x] Manual CI retention regression: run 50456265845 on 90295be: Ubuntu PASS, RTL PASS, Vivado input PASS; Windows FAIL. Windows diagnostics identify missing Get-FileHash cmdlet. Replace with .NET streaming SHA-256, retain existing success/failure/tamper regression. Fresh CI pending; no hardware claim.

## Standard hardware feasibility (2026-12-20)
- [x] First physical Vivado 2022.2 Standard synthesis on 4bc92ac: failed Synth 8-5834, 2082 RAMB18 required / 120 available. No routed timing. CI 50457448017 passed before hardware run.
- [ ] Replace wide partial-write DMA collector RAM with narrow synchronous sample RAM and serialized 32-sample block assembly; retain slot ownership until last read, preserve stall and continuity semantics. Extended stall regression. New RTL CI and Vivado synthesis pending; no resource-fit claim. Standard only for physical iterations; Compact deferred. Other RAMs and timing remain open.

- 2026-12-20: user requested disabling RTL CI during resource optimization. RTL job is opt-in (run_rtl defaults false); test sources retained, not marked PASS. Vivado input packaging now Standard only. Re-enable RTL regression before functional acceptance; manual CI policy unchanged.

- User confirms previous RTL regression passed; current iteration explicitly skips RTL simulation. Standard 02 reported 22/60 BRAM36, 56/80 DSP, 108456/17600 LUT, 60167/35200 FF; placement failed. Standard 03: four synchronous audio history banks, pipelined read with rotation, unchanged four MAC lanes and coefficients; hierarchical synthesis report added. Functional and timing validation pending. Other state memories and I/O wrapper remain open.

### Standard 04 — аппаратный предел 36
- [ ] Подтвердить на XC7Z010 размещение, timing при 100 МГц и непрерывную DMA при максимальной нагрузке; отдельно снять LUT/FF/BRAM/DSP.
- [ ] Проверить останов и атомарную смену маршрутов на двух разных планах одной и той же сборкой; при несовпадении readback не запускать приём.
- [ ] Сравнить 1/36, отказ 37, все голосовые, все цифровые и смешанные маршруты; проверить границы DMA-эпохи и потерю данных.
- Этап подготовки пакета не равен hardware signoff. RTL-симуляции и сборка Compact в этой итерации не запускаются.
- Desktop/архив Standard 04 (коммит `Keep desktop recordings independent of active routes`): сохраняем 93 позиции каталога, дополнительно показываем частоты из архива, историю не привязываем к текущему плану. Подтверждено локально: 72 host-теста, JS-регрессия автопрослушивания и проверка синтаксиса. GitHub CI/RTL не запускались; следующий шаг — проверить рабочий UI/аудио с новым захватом и несколькими источниками.

### Standard 05 — BRAM и конвейер аудиофильтра

- [x] Standard 04 (`8021bc0`), Vivado 2022.2 / XC7Z010: 38 689 LUT (13 042 LUTRAM), 10 362 FF, 45,5 RAMB36-экв., 56 DSP; WNS −15,981 нс на синтезе. `opt_design` успешен; `place_design` остановлен по DRC UTLZ-1, 38 629 LUT / 17 600.
- [x] Standard 05: `pmw_iq_ring` использует 8 отдельных синхронных XPM BRAM-банков при синтезе; 768-битная строка сохраняет все 48-битные FIR-суммы для FFT. Конвейер Standard регистрирует чтение, произведения, суммы и округление с прежними коэффициентами и форматами. Без изменения 36 физических трактов, ABI или аппаратного `profile_id`. Оценка аудио включена в `plan_id`, поэтому новый экспорт голосового плана имеет новый идентификатор при той же сетке.
- [x] Локально: побитовый MAC тест (1280 PCM с backpressure), 36 голосов за 974 такта без backpressure, проверка оборачивания IQ-кольца. Для IQ Icarus использует модель без XPM; это не подтверждение маппинга Vivado.
- [x] Vivado Standard 05 (`4dcc25d`): 24 708/17 600 LUT после opt, 1 779 LUT памяти, 56,5/60 RAMB36-экв., 57 DSP. IQ-кольцо: 16 BRAM и 9 LUT; фазовый буфер: 11 BRAM. Размещение остановилось по UTLZ-1. WNS синтеза −9,654 нс, худший путь в shared squelch.
- [ ] Полный RTL E2E (3 эпохи Standard) и платы/DMA остаются отдельными проверками. CI не запускался; Compact не собирался. Отдельный локальный макротест не заменяет физическую приёмку.

### Standard 06 — логические LUT и тайминг

- [x] Standard: CORDIC по времени делит вычислительный тракт, с FIFO на 64 слова в распределённой памяти; voice PMW2/PCM сохраняют арифметику и порядок, внешний ABI и лимит 36 прежние. Icarus: 144 результата бит-в-бит, 36 результатов FM за 1370 тактов, последний PCM до 1398 из 2000.
- [x] Состояние шумоподавителя Standard разнесено на чтение, проверку непрерывности, расчёт порогов и обратную запись. Для каждого FFT-кадра маршруты уникальны; повтор одного маршрута до записи состояния считается аппаратным fault. Icarus сравнил 733 записи с прежней реализацией, включая 36 открытий, 36 закрытий, 17 пропусков, сброс и нарушение интервала.
- [x] DMA: статический выбор готового блока по прежнему круговому приоритету, сборка и выдача фиксированными сдвигами; цикловая эквивалентность проверена под паузами: 360 записей PMW2 и 4 страницы PMD1 в двух эпохах по 36 каналов (все PCM и все IQ). Раскладка FFT проверена по всем 2 304 бабочкам и 4 608 адресам. Статический тракт FM/DMA/шумоподавителя для Compact прежний. Compact не собирался, GitHub CI не запускался.
- [x] Vivado 2022.2 Standard 06 (`3bd8407`): 18 398 LUT после opt при лимите 17 600 (−6 310 против Standard 05); 59,5/60 RAMB36-экв., 61/80 DSP. Размещение остановлено по DRC UTLZ-1, без route. Синтез WNS −4,970 нс; путь от DSP к регистру результата в FFT-бабочке.

### Standard 07 — запас ресурсов и конвейер FFT

- [x] Вернул прежний DMA-сериализатор (ранее 896 LUT против 1 796 у сдвигового) с сохранением оптимизированных сборщиков. В Standard начала блоков выводятся из непрерывного счётчика и заполнения двух слотов, без отдельной таблицы начальных отметок. Сравнение 360 PMW2-записей и 4 страниц PMD1 под паузами прошло.
- [x] В фазовом масштабировании удалены операции модуля и восстановления знака: одна знаковая прибавка перед сдвигом даёт прежнее округление от нуля на половинах. Проверены 48 сдвигов × 2 238 векторов и насыщение.
- [x] Суммы FIR Standard упакованы без потери точности в 36 бит вместо 48. Расчёт: 64 строки по 576 бит вместо 768, цель — освободить 3 BRAM36. Прочитаны все 512 фаз на предельных знаковых I/Q.
- [x] Standard FFT: арифметика бабочки разнесена на шесть ступеней, теги и ожидание банковской записи продлены. Icarus: 878 побитовых совпадений на бабочке (включая насыщение), 512 правильных бинов по Python-эталону. Сам FFT занял 1 224 такта; загрузка 512 фаз и выдача 36 маршрутов оставляют запас до 2 000 без пауз. Реальные задержки подтвердит Vivado.
- [x] Standard 07 (`402640b`) прошёл place и route: 16 300/17 600 LUT, 54,5/60 BRAM36, 61/80 DSP. Не прошёл setup на 100 МГц: WNS −7,109 нс; TNS −12 771,550 нс, WHS +0,028 нс. Худший путь: готовность IQ-коллектора → поиск следующего маршрута → адрес BRAM FFT. Standalone не равен приёмке платы.

### Standard 08 — разрыв длинного пути ready

- [x] Двухэлементная очередь Standard отделяет ready IQ-коллектора от FFT; без дополнительного BRAM по архитектуре. Адрес FFT регистрируется после чтения таблицы маршрутов. Профиль 36 каналов, FFT512, hop=256, 12,8 MS/s и протоколы не изменены.
- [x] Локальный тест банкового FFT: четыре последовательных кадра по 36 маршрутов со stalls, побитовая сверка и стабильность данных при hold. 1 858 тактов на кадр с загрузкой и выдачей из 2 000 при 100 МГц. Это не замер полной пропускной способности на плате.
- [x] Короткий ADC→приёмник: три плана по 12 кадров при 100 и 95 МГц, без fault; на каждой частоте 504 точных IQ-отсчёта и прежняя PCM-каденция. Это не полная страница PMD1 и не аппаратный тест.
- [ ] Первый Vivado-прогон: 100 МГц с прежней стратегией. Сверить LUT/BRAM, setup/hold и худшие пути после route; попросить только `PMW_Vivado_REPORTS.zip`. Если не закрывается, отдельным прогоном сравнить post-place Explore при 100 МГц. 95 МГц — диагностический режим, дающий 1 900 тактов на кадр при той же входной нагрузке; 90 МГц на проверенном сценарии недостаточно. Не менять частоту платы без проверки полного тракта.

### Standard 09 — облегчённый аппаратный предел 30
- [x] Standard 08 `9ca98f6`: Vivado 2022.2, 100 МГц, place/route прошли; 16 360/17 600 LUT, 54,5/60 BRAM36, 61/80 DSP. WNS −5,002 нс, TNS −8 356,863 нс, WHS +0,058 нс. Новый критический путь: BRAM FFT → выбор банка → каскад DSP квадрата I.
- [x] Регистр I/Q непосредственно перед квадратами в динамическом Standard; номер маршрута, кадр и valid задержаны синхронно. Статический тракт, арифметика, FFT512/hop256, 12,8 MS/s, 25 кГц, AXI и PMW2/PMD1 без изменений. Отдельная сборка 30 слотов уменьшает также аппаратный IQ-лимит до 30; 36 остаётся стандартом по умолчанию. Фабричный тест: 24 приоритетные голосовые + все 6 цифровых, полный каталог 93 не изменён. Идентификатор аппаратного профиля отличается от 36.
- [x] При 30 вместо 36 глубина PCM/IQ 2304→1920 записей, четыре аудиобанка 1152→960; суммарно −36 864 бита полезных данных без учёта состояния. Пороги 2048 и 1024 дают оценку около 4 BRAM36 экономии; точная упаковка, LUT, WNS и запас платы ещё не измерены.
- [x] Icarus: 329 выборок мощности с крайними I/Q, тегами, паузами и сбросом; 30 слотов при 100 и 95 МГц (по 432 точных IQ-отсчёта), и контроль 36 при 100 МГц (504 IQ). В каждом прогоне три эпохи (mixed / all IQ / all voice), проверены частота PCM, отказ для лишнего маршрута и отсутствие fault. Standalone top на 30 и 36 успешно элаборирован.
- [ ] Снять отчёт Standard 09/30 на 100 МГц. Если промах небольшой — проверить на 95 МГц в свежей папке; сравнение с пакетом 09/36 при необходимости разделит эффект размеров и конвейера. Полная RTL/Python-проверка PMD1, интеграция платы/ядра, непрерывная DMA и измерения RF ещё впереди. Профиль 30 предназначен для standalone-пробы, не для подмены 36 в установленной прошивке. GitHub CI и Compact не запускались.

### Standard 10 — конвейер перед BRAM FFT
- [x] Отчёт Vivado 2022.2 Standard 09/30 (`fdb0e9b`): place/route завершились, 0 незатрассированных сетей, 16 073/17 600 LUT, 48/60 BRAM36-экв. и 61/80 DSP; против 08 освободилось 287 LUT и 6,5 BRAM36. WNS −3,869 нс, TNS −5 950,209 нс, WHS +0,046 нс при 100 МГц. Отчёт standalone, без платы, CDC или RF.
- [x] Dynamic Standard: регистры перед/после округления, синхронные теги и start, одна фаза за такт; округление прибавляет перенос к старшей части без изменения арифметики. FFT working ports: отдельные зарегистрированные команды банков, синхронные теги/ROM/valid и дренирование перед сменой страницы. Внешнее чтение FFT остаётся однотактным, новых BRAM по архитектуре нет.
- [x] Локальный Icarus: 2 238 векторов на все 48 сдвигов, 512 точных FFT-бинов по Python, 1 242 такта FFT; 4 кадра по 36 точных маршрутов с паузами по 1 878 тактов из 2 000 (при 95 МГц бюджет 1 900). Standalone top на 30 слотов элаборирован.
- [x] Короткая сквозная симуляция ADC→приёмник: три эпохи на 30 каналах при 100 и 95 МГц (по 432 точных IQ и прежняя PCM-каденция); контроль на 36 каналах при 100 МГц (504 IQ). Без fault. GitHub CI и сборка Compact не запускались.
- [ ] Снять сопоставимый Vivado place/route на 100 МГц для Standard 10/30. Сверить ресурсы, setup/hold и новые критические пути. Полный PMD1 и интеграция платы остаются отдельными этапами приёмки.

### Standard 11 — адресные теги и параллельная запись FFT
- [x] Vivado 2022.2 Standard 10/30 (`f613e29`), 100 МГц: 0 незатрассированных сетей, 16 413/17 600 LUT, 48/60 BRAM36-экв. и 61/80 DSP. WNS −3,415 нс, TNS −2 323,389 нс, WHS +0,085 нс. 24 худших пути идут от stage к зарегистрированным портам записи FFT; худший путь на 78% состоит из задержки межсоединений. Округление фаз не входит в эти 24 пути.
- [x] Dynamic Standard: банк и строка назначения вычисляются из зарегистрированного запроса операндов, а не из текущей стадии рядом с выходом бабочки. Пары банк/строка сопровождают valid. Выбор портов записи параллельный по банкам. Загрузка фаз в простое обходит селектор. Статический тракт, число тактов, протоколы и BRAM по архитектуре без изменений.
- [x] Локальный Icarus: 1 048 576 комбинаций селектора, включая конфликт и приоритет портов; 512 точных FFT-бинов за 1 242 такта; 4 кадра по 36 маршрутов с паузами по 1 878 тактов из 2 000 (та же длительность, что в 10). Элаборация standalone на 30 слотов прошла.
- [x] Полный тест Standard/30 при 100 МГц (Verilator 5.032 + Python): смешанная, all-IQ и all-voice карты по 800 кадров; без fault/overflow. Python подтвердил 28 800 IQ-отсчётов, 90 метрик мощности и 39 386 записей в 26 полных PMD1-страницах. PCM проверен по шкале времени и по значениям до/после упаковки; неполный хвост ограничен и не выдаётся как принятый. 544 кадра недостаточно для доставки последней голосовой метрики через полную страницу, поэтому тест расширен до 800 и теперь требует покрытие метрик всех маршрутов.
- [ ] Сверить ресурсы, setup/hold и новые критические пути в standalone Vivado на 100 МГц; интеграция платы, её DMA и RF остаются отдельными этапами приёмки.

### Standard 12 — голосовой тракт и метки DMA
- [x] Отчёт Vivado 2022.2 Standard 11/30 (`db510d6`), 100 МГц: 0 незатрассированных сетей, 15 648/17 600 LUT, 48/60 BRAM36-экв. и 61/80 DSP. WNS −2,535 нс, TNS −765,705 нс, WHS +0,072 нс. 24 худших пути после route: фазовый регистр FM → масштабирование/округление → история аудиофильтра. Худший путь после синтеза: приоритет DMA → 59-битное вычитание начальной метки PCM, WNS −1,909 нс.
- [x] FM Standard: три фиксированных такта gain/round/saturate с задержкой sidebands и очисткой valid при сбросе. Невалидная фаза остаётся нулевым аудиоотсчётом, а не пропуском. DMA Standard: захват номера и занятости слотов на такте выбора, вычисление метки в первом такте чтения RAM, разбитое вычитание 20/20/19 бит. Новых BRAM и дополнительных тактов на DMA-блок нет по архитектуре; интерфейсы, протоколы и статические ветки не менялись.
- [x] Добавлен компактный отчёт `timing_subsystems_routed.rpt`: до 4000 отрицательных setup-путей, максимум один на endpoint, группы по началу/концу пути. Глобальные проверки setup/hold прежние. Tcl-поведение проверено заглушкой, Vivado требуется для реальной карты.
- [x] Icarus: 1 841 случай FM (включая предельные значения, паузы и сброс в полёте); 476 проверок границ/заёма счётчика; 360 побитово совпавших PMW2-записей в двух DMA-эпохах на 36 маршрутах. Standalone top на 30 слотов элаборирован. Ручной GitHub CI и сборка Compact не запускались.
- [x] Сквозной RTL 100 МГц, Standard/30 (Verilator 5.032 + Python): смешанная, all-IQ и all-voice карты по 800 кадров без fault/overflow. Независимый эталон подтвердил IQ и метрики, Python разобрал 39 386 записей в 26 полных страницах PMD1. Отдельный прогон 11 на тех же входах подтвердил 13 824 побитово равных PCM, 28 800 IQ и 90 метрик; все 26 полных страниц байт-в-байт совпали с 11.
- [ ] Снять сопоставимый standalone-отчёт Vivado 2022.2 на 100 МГц для Standard 12/30, сравнить ресурсы, setup/hold и независимые семейства путей. Полная сборка платы, DMA устройства и RF остаются отдельными этапами приёмки.
