# 03. FPGA и будущая прошивка PMW

> Актуально 26.12.2026: Для последнего userspace-only обновления Vivado не нужен: полная RAM-упаковка уже создана. Clean kernel/full-board build — отдельная незакрытая задача. Не прошивать flash. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

## Существующий стенд синтеза
Требуется Vivado с поддержкой Zynq XC7Z010. Сверить part xc7z010clg225-1 с фактической платой. После установки Python-зависимостей из 02:
```sh
python fpga/synthesis/prepare_channelizer.py build/standard --profile standard
vivado -mode batch -source fpga/synthesis/synth_channelizer.tcl -tclargs build/standard
```
Аналогично для экспериментального compact (заменить standard в обоих местах). Генерируются profile.vh, profile.json, fir.mem, twiddle.mem, отчёты utilization/timing/DRC и DCP. Это standalone-канализатор, не полноценный проект платы и не прошивка. Скрипт не выдаёт pluto.frm. Vivado на текущем этапе не запускался. Нельзя считать факт прохождения симуляции доказательством выполнения 100 МГц на кристалле.

## Интеграция (ещё не реализована)
- Зафиксировать совместимую версию ADI firmware и соответствующие HDL/Linux/Buildroot под фактическую ревизию.
- Включить PMW в HDL-проект Pluto, соединить AD9363 RX, тактирование, управление и DMA с PS.
- Проверить полный голосовой тракт, цифровые IQ-каналы, потери, синтез, timing, DRC и бюджет ресурсов.
- Реализовать ARM-драйвер/сервис, AIS/DSC, хранение, защищённый сетевой интерфейс и Buildroot-пакет.
- Собрать согласованный образ firmware штатными инструментами ADI. Версия Vivado должна соответствовать выбранному тегу ADI, а не произвольной последней версии.
- Проверить загрузку, восстановление, чувствительность, длительный приём, нагрев, нагрузку, целостность архива и пропускную способность.
- Только затем опубликовать подписанный или снабжённый SHA256 релиз PMW с pluto.frm и инструкцией отката.

Исходники ADI: [plutosdr-fw](https://github.com/analogdevicesinc/plutosdr-fw), [HDL](https://github.com/analogdevicesinc/hdl), [Linux](https://github.com/analogdevicesinc/linux), [Buildroot](https://github.com/analogdevicesinc/buildroot). Актуальные команды сборки базового образа см. [README ADI](https://github.com/analogdevicesinc/plutosdr-fw/blob/master/README.md) для выбранного тега. Сборка неизменённого ADI образа не добавляет PMW.

## Установка будущего релиза
До публикации совместимого PMW-релиза этот шаг заблокирован. После публикации проверить ревизию, SHA256, требования к питанию/хранилищу и наличие официальной прошивки для восстановления. Применять процедуру Mass Storage Update из 01 только при явном подтверждении совместимости релиза. Не загружать .dcp, .mem или произвольный .bit на диск Pluto.
