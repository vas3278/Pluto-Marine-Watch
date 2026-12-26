# 02. Программный стенд PMW

> Актуально 26.12.2026: Эта инструкция относится к host/source runtime, не требуется для полного ZIP. См. инструкцию 08. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

## На ПК (Windows / Linux)
Установить Python 3.12 (версия CI), Git. В терминале:
```sh
git clone --branch architecture-marine-profiles https://github.com/vas3278/Pluto-Marine-Watch.git
cd Pluto-Marine-Watch
git checkout 6223d7e17c335cc3ef1a6e4fd3eec0681487e59c
python -m pip install -r fpga/reference/requirements.txt
python -m unittest discover -s tests -v
python -m unittest discover -s fpga/reference -v
```
В Linux при необходимости использовать python3 или виртуальное окружение. Для RTL установить Icarus Verilog; затем python fpga/testbench/run.py. Последний снимок не означает подтверждённый зелёный CI: проверить Actions.

## Локальный сервер приёмника
Из корня репозитория (каталог data создать заранее):
```sh
python -m pmw.receiver_http --db data/receiver.sqlite --quota-bytes 32000000 --port 8090 --machine-port 8091 --device-id pluto
```
Открыть http://127.0.0.1:8090/ и http://127.0.0.1:8091/api/v1/health. Сервер работает без радиотракта; прослушивание отвечает 503, пока не подключён источник LiveAudio. 32 МБ — логический лимит записей, не физический лимит SQLite.

Для просмотра тестовой записи открыть второй терминал из корня:
```sh
python -c "from pmw.receiver_log import ReceiverLog; from pmw.audio_events import AudioEvents; l=ReceiverLog('data/receiver.sqlite',32000000); a=AudioEvents(l,'pluto','demo',{16:156800000}); a.ingest(16,0,bytes(32000),True); a.close()"
```
Это синтетическая тишина, не принятые переговоры. Обновить архив в браузере.

## Компьютерный клиент
```sh
python -m pmw.machine_client --url http://127.0.0.1:8091 --device-id pluto --db data/desktop.sqlite
```
Ctrl+C завершает клиент, курсор сохраняется. ASR и реальный AIS/DSC ещё не подключены. Демонстрационный ситуационный сервер отдельно: python -m pmw.server --demo --db data/demo.sqlite, порт 8080.

## Необязательный стенд на самом Pluto (не прошивка)
Только если проверены Python >=3.10, sqlite3 и свободное место в /tmp, а также имеется отдельное writable-хранилище для базы. При отсутствии Python остановиться; не устанавливать пакеты вслепую в rootfs. На ПК из корня репозитория:
```sh
ssh root@192.168.2.1 "mkdir -p /tmp/pmw-test"
scp -r pmw protocol config root@192.168.2.1:/tmp/pmw-test/
ssh root@192.168.2.1
```
На Pluto:
```sh
cd /tmp/pmw-test
python3 -c "import sqlite3; print(sqlite3.sqlite_version)"
```
Для краткой проверки пустого журнала допустима временная RAM-база с малым лимитом:
```sh
python3 -m pmw.receiver_http --db /tmp/pmw-test/rx.sqlite --quota-bytes 1000000 --port 8090 --machine-port 8091 --device-id pluto
```
Оставить процесс в foreground; из другого терминала ПК пробросить локальные порты (если SSH-сервер разрешает):
```sh
ssh -N -L 8090:127.0.0.1:8090 -L 8091:127.0.0.1:8091 root@192.168.2.1
```
Открыть те же localhost URL на ПК. Остановить процесс Ctrl+C. /tmp не постоянное хранилище. Не запускать длительную запись в RAM/внутреннюю flash; не делать автозапуск, не менять штатный образ. Этот стенд не включает реальный RF, DMA или декодирование. Сценарий на Pluto пока не проверен аппаратно.
