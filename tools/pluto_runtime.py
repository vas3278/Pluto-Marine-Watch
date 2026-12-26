"""Preflight and foreground launch of autonomous Pluto runtime. No rootfs or flash changes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]

def check_storage_headroom(storage,physical,reserve):
    """Existing SQLite allocation is already part of the archive budget."""
    import stat
    logical=allocated=0
    for name in ("ring.sqlite","ring.sqlite-wal","ring.sqlite-shm"):
        try:info=(storage/name).lstat()
        except FileNotFoundError:continue
        if not stat.S_ISREG(info.st_mode):raise ValueError("unsafe existing archive file: "+name)
        logical+=info.st_size
        allocated+=min(info.st_size,getattr(info,"st_blocks",0)*512)
    if logical>=physical:raise OSError("existing archive exceeds physical storage limit")
    if shutil.disk_usage(storage).free<physical-allocated+reserve:
        raise OSError("insufficient free storage for budgets")
    return allocated

def preflight(storage,quota,physical,reserve):
    if sys.version_info<(3,10):raise RuntimeError("Python >=3.10 required")
    import sqlite3
    if not 0<quota<physical or physical<1048576 or reserve<0:raise ValueError("invalid budgets")
    storage=Path(storage).resolve(strict=True)
    if not storage.is_dir():raise ValueError("storage must be an existing directory")
    # Require explicit separate filesystem, not the root filesystem or /tmp.
    if storage.stat().st_dev==Path("/").stat().st_dev or storage==Path("/tmp") or Path("/tmp") in storage.parents:
        raise ValueError("use a dedicated external storage filesystem")
    check_storage_headroom(storage,physical,reserve)
    with tempfile.TemporaryDirectory(dir=storage,prefix=".pmw-check-") as d:
        db=sqlite3.connect(str(Path(d)/"probe.sqlite"))
        try:
            if db.execute("PRAGMA journal_mode=WAL").fetchone()[0]!="wal":raise RuntimeError("WAL unsupported")
            db.execute("CREATE TABLE probe (x INTEGER)")
            db.execute("INSERT INTO probe VALUES (1)")
            db.commit()
            if db.execute("SELECT x FROM probe").fetchone()[0]!=1:raise RuntimeError("SQLite write check failed")
        finally:db.close()
    manifest=ROOT/"MANIFEST.json"
    if manifest.exists():
        for name,digest in json.loads(manifest.read_text())["sha256"].items():
            file=(ROOT/name).resolve()
            if ROOT not in file.parents or hashlib.sha256(file.read_bytes()).hexdigest()!=digest:
                raise RuntimeError("bundle integrity failure: "+name)
    return dict(python=sys.version.split()[0],sqlite=sqlite3.sqlite_version,storage=str(storage),
                free_bytes=shutil.disk_usage(storage).free,quota_bytes=quota,physical_limit_bytes=physical,reserve_bytes=reserve)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("check","start"))
    p.add_argument("--storage",type=Path,required=True)
    p.add_argument("--quota-bytes",type=int,required=True)
    p.add_argument("--physical-limit",type=int,required=True)
    p.add_argument("--reserve-bytes",type=int,required=True)
    p.add_argument("--input",type=Path)
    p.add_argument("--input-format",choices=("pmw1","dma32","dma_compact","dma_pages"),default="pmw1")
    p.add_argument("--dma-reader",choices=("auto","sync","native"),default="auto")
    p.add_argument("--profile",choices=("standard","compact"),default="standard")
    p.add_argument("--standard-capacity",type=int,choices=(30,36),default=36)
    p.add_argument("--plan",type=Path,help="Explicit receiver plan request")
    p.add_argument("--allow-extended-tuning",action="store_true")
    p.add_argument("--rx-only-board",action="store_true")
    p.add_argument("--bench-route-control",type=Path)
    p.add_argument("--confirm-bench-rf-configured",action="store_true")
    p.add_argument("--ui-bind",default="127.0.0.1")
    p.add_argument("--bench-quiet-calibration",type=Path)
    p.add_argument("--fm-squelch",action="store_true")
    p.add_argument("--bench-sql-settings",type=Path)
    p.add_argument("--ais-decode",action="store_true",help="Opt-in receive-only AIS native companion")
    p.add_argument("--port",type=int,default=8090)
    p.add_argument("--machine-port",type=int,default=8091)
    a=p.parse_args()
    try:
        if a.standard_capacity!=36 and (a.profile!="standard" or not a.input):
            raise ValueError("--standard-capacity 30 requires Standard with --input")
        if a.ais_decode and (not a.input or a.profile!="standard" or a.input_format!="dma_pages"):
            raise ValueError("--ais-decode requires Standard DMA pages with --input")
        report=preflight(a.storage,a.quota_bytes,a.physical_limit,a.reserve_bytes)
        print(json.dumps(report,indent=2),flush=True)
        if a.action=="check":return 0
        args=[sys.executable,"-m","pmw.receiver_service" if a.input else "pmw.receiver_http",
              "--db",str(Path(report["storage"])/"ring.sqlite"),"--quota-bytes",str(a.quota_bytes),
              "--physical-limit",str(a.physical_limit),"--reserve-bytes",str(a.reserve_bytes),
              "--port",str(a.port),"--machine-port",str(a.machine_port)]
        if a.input:
            args+=["--input",str(a.input.resolve(strict=True)),"--input-format",a.input_format,
                   "--ui-bind",a.ui_bind,"--profile",a.profile,"--dma-reader",a.dma_reader,
                   "--standard-capacity",str(a.standard_capacity)]
            if a.rx_only_board:args+=["--rx-only-board"]
            if a.ais_decode:args+=["--ais-decode"]
            if a.fm_squelch:args+=["--fm-squelch"]
            if a.plan:args+=["--plan",str(a.plan.resolve(strict=True))]
            if a.bench_quiet_calibration:
                args+=["--bench-quiet-calibration",str(a.bench_quiet_calibration.resolve(strict=True))]
            if a.bench_sql_settings:args+=["--bench-sql-settings",str(a.bench_sql_settings)]
            if a.allow_extended_tuning:args+=["--allow-extended-tuning"]
            if a.bench_route_control:
                args+=["--bench-route-control",str(a.bench_route_control.resolve(strict=True))]
            if a.confirm_bench_rf_configured:args+=["--confirm-bench-rf-configured"]
        elif a.ui_bind!="127.0.0.1":
            raise ValueError("archive-only bench uses SSH forwarding")
        elif (a.plan or a.fm_squelch or a.bench_quiet_calibration or a.allow_extended_tuning or a.bench_route_control or
              a.confirm_bench_rf_configured or a.rx_only_board or a.profile!="standard"):
            raise ValueError("receiver plan and route options require --input")
        os.chdir(ROOT)
        os.execv(sys.executable,args)
    except (OSError,ValueError,RuntimeError,ImportError) as exc:
        print("PMW preflight failed: "+str(exc),file=sys.stderr)
        return 2
if __name__=="__main__":raise SystemExit(main())
