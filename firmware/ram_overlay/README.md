# Точный RAM overlay Area06/30 — повторная упаковка, не новая сборка Linux/FPGA
Этот рецепт относится к commit 2630241f62ce84dcc48a3ae967c563ca4e5e2121 и выданному Full Bench. Для воспроизведения старого ZIP используйте checkout этой ревизии. Новейшая source-only итерация имеет NEXT_SOURCE_MANIFEST.json и next_overlay_manifest.json, базой является уже выданный Full Bench; не используйте старый pack_final.py с новым manifest до адаптации по команде сборки.

Вход — отдельно сохранённый pluto_pmw_area06_30_ais_bench.zip (SHA256 57aff7052564482bb4d9cde171b18448be0686c3da843545bd45af5f6bd1af89); обязательный DFU SHA256 ad4c524e2e2728041385ea545a69b72885c83c4ff26fceb3a6e9aef87b7aec39. Этот бинарный вход и полный выданный ZIP в Git не хранятся. Не подменять архив другой версией. Не нужен Vivado/Buildroot для изменённого только userspace overlay; для clean hardware/kernel build требуются исходники и полный независимый набор проверок.

В корне репозитория:
```sh
python firmware/ram_overlay/prepare_full_overlay.py --out stage
python firmware/ram_overlay/pack_final.py --base /path/to/pluto_pmw_area06_30_ais_bench.zip --overlay stage --manifest firmware/ram_overlay/overlay_manifest.json --evidence firmware/ram_overlay/evidence.json --readme installation/08_AREA06_FULL_RAM.md --out out
```

Проверяются исходные хеши и ровно 24 production paths, 5 новых файлов, 1449 неизменных raw CPIO records. Пересчитываются FIT ramdisk hash и DFU CRC. Все остальные hardware/native payloads byte-identical. Точные файлы boot/controller и ARM ELF зафиксированы в firmware/runtime-overlay/ как extracted reference; новый stock Buildroot не включает их автоматически. Не устанавливать эти файлы на обычную stock-прошивку отдельно. Репак не пишет устройство и не заменяет физическую приёмку. Windows loader scripts в firmware/windows_ram_loader; полная версия ZIP содержит комплект vendor dfu-util/DLL и исходные лицензии. Инструкции: [RAM загрузка](../../installation/08_AREA06_FULL_RAM.md).

## Следующая итерация FM auto v2 (ABI 2)
NEXT_SOURCE_MANIFEST содержит 13 точных исходных путей относительно уже выданного Full Bench, включая новый launcher и pluto_runtime, и отдельно SHA проверенного ARM ELF FM auto v2 (ABI 2, старый v1 несовместим). next_overlay_manifest проверяет только исходники; при команде сборки добавить один ARM ELF, и использовать allowlist двух новых скриптов с сохранённым mode (launcher 0755, tools 0644). Не применять старый pack_final.py без адаптации к Full Bench. Сборка/прошивка целого образа в этой итерации не выполнялась.

## Комплект FM auto v2: RAM и отдельный flash-кандидат

`pack_auto_v2.py` проверяет выданный Full Bench и exact candidate ZIP 1677fab, 13 source paths и один ABI2 ELF. Результат: RAM bundle с безопасным RAM Loader и Flash Tool для подготовки backup; отдельный flash bundle с тем же FIT и разрешённым только `firmware.dfu`. Инструкции: [RAM](../../installation/09_AREA06_AUTO_RAM.md), [первый flash и восстановление](../../installation/10_AREA06_FIRST_FLASH.md).

```sh
python firmware/ram_overlay/pack_auto_v2.py --base /path/pluto_pmw_area06_30_full_bench.zip --candidate /path/PMW_FM_AUTO_v2_native_candidate.zip --out out
```

Ни один packer не открывает USB и не пишет устройство. U-Boot 4bdff59 и pinned 90401ce: SF firmware 0x200000/0x1e00000, RAM два target; SF пять target; `dfu_sf` обновляет fit_size по завершении. Flash Tool проверяет реальные targets, backup/его хеши, два чтения firmware, неподменяемость boot/factory, валидную CRC окружения, повторное чтение FIT после записи; только ALT1 разрешён для -D; boot/env/spare/factory не записываются приложением. U-Boot сам сохраняет fit_size. 14 synthetic/mock regression tests в `tests/test_pluto_flash_tool.py`. Физическая USB/flash приёмка пока не проводилась.

## Auto v2 Batch RAM hotfix
Из точного ранее выданного `pluto_pmw_area06_30_auto_ram.zip` (SHA c111793edc036052925be4c0a9c8b1a173ba8ab92921bc2e4bf28b9ac3fcdaef):
`python firmware/ram_overlay/pack_auto_batch.py --base /path/pluto_pmw_area06_30_auto_ram.zip --out /path/out --revision $(git rev-parse HEAD)`
Строго два Python файла, остальные CPIO entries и FIT FPGA/Linux/DTB byte identical. Никакого FLASH_MANIFEST, старый flash-кандидат отложен. [Evidence](auto_batch_validation.json).

### Auto Speech ABI3 RAM (собрана 26.12.2026)
После Auto Batch source-only `FM SQL native ABI3` и selected live: собирается companion из `arm/fm_sql/pmw_fm_sql.c` прежним pinned GCC12 Cortex-A9 hard-float build.sh, проверяется ABI3 (ABI2 ELF с новой Python-обвязкой не работает). Точный исходный образ Auto Batch ZIP `31e38c01a99c1b80120d5483236d3e8d4c1698b2dec416a271444fd347e83d98`, DFU `eb8688ed03f84079a8b6ed596066515a06696a7bee7393d98f4550ad2951c943`. Explicit overlay в существующие пути `pmw/{admin.html,audio_archive.py,audio_events.py,audio_presentation.js,fm_squelch.py,index.html,local_archive.py,receiver_service.py,receiver_http.py,live_audio.py,live_listen.js,libpmw_fm_sql.so}`. Сверить старые raw paths/permissions и SHA, все прочие CPIO entries, FPGA/Linux/DTB, native AIS/DMA неизменны; обновить manifest и loader NAME/SIZE/SHA. Только RAM, без FLASH_MANIFEST. По команде оператора сборка создана: 1464 из 1476 CPIO entries не изменены, native ABI3 SHA точно совпадает с проверенным ARM ELF. Физические тесты впереди. [Инструкция](../../installation/12_AREA06_AUTO_SPEECH_RAM.md), [хеши ZIP/DFU](auto_speech_release_evidence.json).

```sh
CROSS_ROOT=/path/to/gcc12-root sh arm/fm_sql/build.sh arm /path/to/libpmw_fm_sql_v3_arm.so
python firmware/ram_overlay/pack_auto_speech.py --base /path/pluto_pmw_area06_30_auto_batch_ram.zip --out out --revision d9cb8e1744854f6599354f0607df2e0e6878741b --native /path/to/libpmw_fm_sql_v3_arm.so
```


### Auto Speech live monitor RAM (собрана 26.12.2026)
После физической диагностики CH73 новый monitor SQL/raw устраняет лишние HTTP reconnects; для новой RAM упаковки только `pmw/receiver_http.py`, `pmw/live_listen.js`, `pmw/receiver_service.py` поверх точного Auto Speech ZIP `994e491c2d8df8b09511372b5de7c0db66a12919c6e89d7a75e8a42d1d99f4ba` (DFU `464a765909e115f7de8afcf2fc587b620ed8629df38601f3986b37be10ce18ed`). Все остальные CPIO, включая native ELF, FIT FPGA/kernel/DTB, неизменны. Сборка по команде оператора, RAM-first. Результат: [хеши ZIP/DFU](live_monitor_release_evidence.json), [инструкция](../../installation/13_AREA06_LIVE_MONITOR_RAM.md), [результаты диагностики и тестов](../../docs/AREA06_FULL_BENCH.md). 1473/1476 raw CPIO неизменны.

```sh
python firmware/ram_overlay/pack_live_monitor.py --base /path/pluto_pmw_area06_30_auto_speech_ram.zip --out out --revision 4f642ca4e0e98e192fd2584793ded1025268eda7
```

### Live Scheduler RAM (последняя проверка перед flash)
Поверх точного Live Monitor ZIP `2bfc7bc239b21028866bf0c8e4c789777c95cd1fc5aa8415f38d9013920d6695` только `pmw/live_listen.js`. Рецепт и проверка: `python firmware/ram_overlay/pack_live_scheduler.py --base /path/pluto_pmw_area06_30_live_monitor_ram.zip --out out --revision 2d39eef98806e6fad0204ac857cc14aaf62cfc59`. [Тесты](live_scheduler_validation.json), [инструкция](../../installation/14_AREA06_LIVE_SCHEDULER_RAM.md), [хеши результата](live_scheduler_release_evidence.json). 1475/1476 raw CPIO неизменны, FPGA/Linux/DTB и все ELF неизменны. Только RAM, backup tool не разрешает запись нового PMW. Первый flash отдельным пакетом после физической проверки и backup.

### Постоянная запись после проверенного RAM
`pack_qualified_flash.py` проверяет точный RAM ZIP/FIT/runtime manifest и отдельную запись физической приёмки с явным согласием оператора, привязанную к SHA256 ZIP/DFU и runtime_revision. Только тогда создаёт FRM-only комплект с **тем же** RAM DFU (источник для локального pluto.frm), schema 3 `stock_frm_only`. Прямая SF запись PMW в GUI отключена: для защищённого DFU на 32 МиБ безопасный консервативный предел 22 МиБ, а Plan Control больше. Backup и проверка чтением SF остаются read-only, оригинальный откат допускается до 22 МиБ. [Инструкция](../../installation/15_QUALIFIED_FLASH.md). 20 офлайн unit tests. Никаких записей устройства при упаковке, не подделывать qualification.

### Plan Control RAM (source candidate)
Точный базовый Live Scheduler ZIP `696aa77fa361399e23330d9a011def278a62d2c529cccf870e761ae94b55a5cb`, DFU `c8bc5e273b60d068e41d5b4fbe88d09283b7ee8ebe319939cd091cd065409dea`. Пакет `pack_plan_control.py --base ... --manifest plan_control_validation.json --native /path/to/verified/libpmw_ais_rx.so --out out` требует точные commit/tree, разрешённые source paths, SHA старых и новых CPIO, ARM ELF (включая источник/build SHA), неизменные аппаратные FIT payloads и остальные CPIO, обновляет RAM loader/Flash Tool с новой проверкой. Не добавляет FLASH_MANIFEST. [Инструкция](../../installation/16_AREA06_PLAN_CONTROL_RAM.md). Запись только после реальной приёмки этого же образа и backup.
