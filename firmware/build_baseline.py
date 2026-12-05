"""Build the pinned STOCK ADI baseline, never a PMW firmware image."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
LOCK=json.loads((ROOT/"firmware/upstream-lock.json").read_text())

def run(argv,cwd=None):
    subprocess.run(argv,cwd=cwd,check=True)

def capture(argv,cwd=None):
    return subprocess.check_output(argv,cwd=cwd,text=True).strip()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work",type=Path,required=True)
    parser.add_argument("--vivado-settings",type=Path,required=True)
    parser.add_argument("--jobs",type=int,default=4)
    args=parser.parse_args()
    settings=args.vivado_settings.resolve(strict=True)
    if not 1<=args.jobs<=32: parser.error("jobs must be 1..32")
    version=capture(["bash","-c",'source "$1" >/dev/null && vivado -version',"bash",str(settings)])
    if not re.search(r"Vivado v2022\.2\b",version): raise RuntimeError("Vivado 2022.2 required")
    work=args.work.resolve()
    work.mkdir(parents=True,exist_ok=True)
    source=work/"adi-v038"
    if not source.exists():
        run(["git","clone","--branch",LOCK["tag"],"--single-branch",LOCK["repository"],str(source)])
    if capture(["git","rev-parse","HEAD"],source)!=LOCK["commit"]:
        raise RuntimeError("upstream revision mismatch")
    if capture(["git","status","--porcelain","--untracked-files=no"],source):
        raise RuntimeError("upstream tree has tracked changes")
    run(["git","submodule","update","--init","--recursive"],source)
    for name,expected in LOCK["submodules"].items():
        if capture(["git","rev-parse","HEAD"],source/name)!=expected:
            raise RuntimeError("submodule revision mismatch: "+name)
        if capture(["git","status","--porcelain","--untracked-files=no"],source/name):
            raise RuntimeError("dirty submodule: "+name)
    run(["make","-j"+str(args.jobs),"TARGET=pluto","VIVADO_VERSION=2022.2",
         "VIVADO_SETTINGS="+str(settings)],source)
    image=source/"build/pluto.frm"
    if not image.is_file() or image.stat().st_size==0: raise RuntimeError("missing stock firmware output")
    result=dict(kind="STOCK_ADI_NOT_PMW",lock=LOCK,vivado_version=version,
                path=str(image),bytes=image.stat().st_size,
                sha256=hashlib.sha256(image.read_bytes()).hexdigest())
    (work/"stock-baseline-report.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))

if __name__=="__main__": main()
