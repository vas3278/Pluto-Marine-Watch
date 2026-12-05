"""Read-only stock Pluto RF/USB capture; no tuning, TX, flash or register writes."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time

def run(uri,out,samples,buffer,timeout):
    out.mkdir(parents=True,exist_ok=False)
    report=dict(uri=uri,requested_samples=samples,buffer_samples=buffer,
                status="failed",scope="stock IIO only; no PMW FPGA verification")
    try:
        for name in ("iio_info","iio_readdev"):
            if not shutil.which(name):
                raise RuntimeError(f"{name} not found on PATH")
        info=subprocess.run(["iio_info","-u",uri],capture_output=True,timeout=30)
        (out/"iio_info.txt").write_bytes(info.stdout+info.stderr)
        if info.returncode: raise RuntimeError("iio_info failed")
        start=time.monotonic()
        with (out/"rx_iq.bin").open("wb") as stream:
            capture=subprocess.run(["iio_readdev","-u",uri,"-b",str(buffer),"-s",str(samples),
                       "cf-ad9361-lpc","voltage0","voltage1"],stdout=stream,
                       stderr=subprocess.PIPE,timeout=timeout)
        seconds=time.monotonic()-start
        (out/"capture_stderr.txt").write_bytes(capture.stderr)
        size=(out/"rx_iq.bin").stat().st_size
        with (out/"rx_iq.bin").open("rb") as stream:
            digest=hashlib.sha256()
            for chunk in iter(lambda:stream.read(1024*1024),b""): digest.update(chunk)
        report.update(bytes=size,expected_bytes=samples*4,elapsed_s=seconds,
                      transfer_bytes_s=size/seconds,sha256=digest.hexdigest(),
                      returncode=capture.returncode)
        if capture.returncode or size!=samples*4:
            raise RuntimeError("capture size or return code mismatch")
        report["status"]="capture_ok"
    except (OSError,RuntimeError,subprocess.TimeoutExpired) as exc:
        report["error"]=str(exc)
    finally:
        (out/"report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
    return 0 if report["status"]=="capture_ok" else 1

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uri",default="ip:192.168.2.1")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--samples",type=int,default=1048576)
    parser.add_argument("--buffer",type=int,default=32768)
    parser.add_argument("--timeout",type=int,default=120)
    args=parser.parse_args()
    if not 1<=args.buffer<=args.samples<=16777216 or args.samples%args.buffer or args.timeout<1:
        parser.error("samples must be a positive buffer multiple, <= 16777216")
    return run(args.uri,args.out,args.samples,args.buffer,args.timeout)

if __name__=="__main__": raise SystemExit(main())
