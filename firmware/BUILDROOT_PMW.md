# PMW userspace Buildroot integration

> Актуально 26.12.2026: Описанный standalone Buildroot остаётся source-only/manual. Фактический RAM-пакет содержит Python3.11, controller/auto-start и проверенные native ELF; они отдельно зафиксированы в runtime-overlay. Clean stock build с ними не квалифицирован. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Pinned ADI v0.38 / Buildroot f70f4aff40bcc16e3d9a920984d034ad108f4993.
The pinned Python recipe specifies Python 3.11.5. PMW selects Python3, SQLite and zlib.
The package is a BR2_EXTERNAL tree; no edits to the stock ADI checkout are required.
No init script, network exposure or automatic recording is installed.

With a clean recursively initialized pinned ADI checkout and upstream Linux build prerequisites:
```sh
python3 firmware/build_pmw_rootfs.py --adi /path/to/adi-v038 --output /path/to/new-pmw-config --configure-only
python3 firmware/build_pmw_rootfs.py --adi /path/to/adi-v038 --output /path/to/new-pmw-build --jobs 4
```
Use a fresh separate output directory for each command. The first command verifies Kconfig only. The second cross-builds userspace and checks expected target files and rootfs.cpio.gz.
This rootfs is not a flashable Pluto firmware. The official parent Makefile resets the Buildroot defconfig, so do not simply invoke the stock parent firmware build expecting PMW to survive. Full FIT/FRM integration remains a separate task, after image size, boot RAM, kernel and FPGA gates.

On a validated booted PMW rootfs:
```sh
python3 -c 'import sqlite3,zlib; print(sqlite3.sqlite_version)'
pmw-runtime check --storage /mnt/pmw-test --quota-bytes 16000000 --physical-limit 64000000 --reserve-bytes 16000000
```
Use actual dedicated mounted storage and verified budgets. No automatic startup or flash writes. This is a development package, not a released image. Cross-build and board boot not yet verified.
