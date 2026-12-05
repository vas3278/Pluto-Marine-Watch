# 04. Ссылки и комплект поставки

| Назначение | Ссылка | Статус |
|---|---|---|
| PMW исходники | [Рабочая ветка](https://github.com/vas3278/Pluto-Marine-Watch/tree/architecture-marine-profiles) | Разработка |
| PMW ZIP | [Снимок исходников 6223d7e](https://github.com/vas3278/Pluto-Marine-Watch/archive/6223d7e17c355cc3ef1a6e4fd3eec0681487e59c.zip) | Не прошивка |
| PMW firmware | [Релизы проекта](https://github.com/vas3278/Pluto-Marine-Watch/releases) | Нет опубликованных релизов на момент проверки |
| PMW тесты | [Actions](https://github.com/vas3278/Pluto-Marine-Watch/actions) | Проверять выбранный коммит |
| Официальный firmware Pluto | [ADI Releases](https://github.com/analogdevicesinc/plutosdr-fw/releases) | Выбрать совместимый релиз |
| Драйверы Windows | [ADI Windows Drivers](https://wiki.analog.com/university/tools/pluto/drivers/windows) | Официальная инструкция |
| Linux / udev | [ADI Linux Drivers](https://wiki.analog.com/university/tools/pluto/drivers/linux) | Официальная инструкция |
| Восстановление DFU | [ADI Firmware Updates](https://wiki.analog.com/university/tools/pluto/users/firmware) | Официальная инструкция |
| IIO | [libiio releases](https://github.com/analogdevicesinc/libiio/releases) | Диагностика |
| Python | [python.org/downloads](https://www.python.org/downloads/) | ПК, версия 3.12 для тестов |
| Git | [git-scm.com/downloads](https://git-scm.com/downloads) | ПК |
| Vivado | [AMD Vivado](https://www.amd.com/en/products/software/adaptive-socs-and-fpgas/vivado.html) | Версия под тег ADI |
| Icarus Verilog | [iverilog](https://github.com/steveicarus/iverilog) | RTL-симуляция |
| ARM приложения | [ADI Embedded Code](https://wiki.analog.com/university/tools/pluto/devs/embedded_code) | Интеграция |

Будущий пакет PMW должен содержать pluto.frm, манифест совместимости, SHA256, release notes, процедуру восстановления, зависимости и клиент Windows/Linux. Сейчас ссылки на готовые PMW бинарники отсутствуют, поскольку они не созданы.
