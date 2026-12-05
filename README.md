# Pluto Marine Watch v0.0.5

Python 3.10+, no third-party dependencies. Run `python -m pmw.server --demo --db data/demo.sqlite` and open http://127.0.0.1:8080. Tests: `python -m unittest discover -s tests -v`.

Synthetic own ship, three AIS-like targets, RMC/HDT, local plot, range/orientation, bearings and CPA/TCPA. Negative TCPA means past closest approach; CPA is constrained to future time. Not for navigation. No real radio or AIS input yet. Localhost only; no authentication. License not yet approved.

Network NMEA: `python -m pmw.server --nmea tcp://192.0.2.10:10110` (replace example IP with authorized gateway), or `--nmea udp://127.0.0.1:10110` (bind to configured local interface). Demo and network modes are exclusive. Position and heading expire after 15 seconds. AIS and Signal K are pending.

## DSP development (v0.0.7 work in progress)

The receiver is not yet a deployable Pluto firmware. The external server
prototype above remains unchanged. The streaming floating-point reference
now includes an optimized FIR and simultaneous hybrid frequency routing:
[architecture decision](fpga/reference/ARCHITECTURE_DECISION.md),
[filter results](fpga/reference/FILTER_RESULTS.md),
[hybrid channelizer](fpga/reference/HYBRID.md).

Run DSP regressions with:
```
python -m pip install -r fpga/reference/requirements.txt
python -m unittest discover -s fpga/reference -v
python fpga/reference/filter_design.py
python fpga/reference/dense_benchmark.py
```

## Installation / Установка

[Русскоязычная инструкция по подготовке Pluto, запуску стенда, сборке FPGA и загрузкам](installation/README.md).
No deployable PMW firmware has been released yet.

## Development roadmap / План разработки

[TODO.md — подробный рабочий план, приоритеты, критерии приёмки и текущие блокеры](TODO.md).
