"""Build a reproducible source-only Pluto runtime bundle; no firmware or dependencies."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
def build(output):
    files=[]
    for directory,extensions in (("pmw",{".py",".html",".js"}),("protocol",{".py"}),("config",{".json"})):
        files.extend(p for p in (ROOT/directory).iterdir() if p.is_file() and p.suffix in extensions)
    files.extend(ROOT/p for p in ("tools/pluto_ui_probe.py","tools/pluto_runtime.py","installation/07_AUTONOMOUS_RUNTIME.md","installation/06_AUTONOMOUS_UI_BENCH.md","installation/08_AREA06_FULL_RAM.md","docs/AREA06_FULL_BENCH.md"))
    manifest={}
    output=Path(output)
    with zipfile.ZipFile(output,"x",compression=zipfile.ZIP_DEFLATED) as z:
        def add(name,data):
            info=zipfile.ZipInfo(name,date_time=(2020,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=0o644<<16
            z.writestr(info,data)
        for file in sorted(files):
            name=file.relative_to(ROOT).as_posix()
            data=file.read_bytes()
            manifest[name]=hashlib.sha256(data).hexdigest()
            add(name,data)
        add("MANIFEST.json",json.dumps({"format":1,"scope":"source runtime only; no FPGA or Linux image","sha256":manifest},sort_keys=True,indent=2).encode())
    return output
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    print(build(a.out))
if __name__=="__main__":main()
