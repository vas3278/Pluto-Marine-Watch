"""Create a self-contained standalone Vivado input ZIP (not a board bitstream)."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
def package(output,profile, *, standard_capacity=36):
    output=Path(output).resolve()
    if output.exists():raise FileExistsError(output)
    revision=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
    if subprocess.check_output(["git","-C",str(ROOT),"status","--porcelain","--untracked-files=no"],text=True).strip():
        raise ValueError("commit tracked changes before packaging")
    with tempfile.TemporaryDirectory() as tmp:
        generated=Path(tmp)/"generated"
        subprocess.run([sys.executable,str(ROOT/"fpga/synthesis/prepare_channelizer.py"),str(generated),"--profile",profile,"--standard-capacity",str(standard_capacity)],check=True)
        files={str(p.relative_to(ROOT)).replace("\\","/"):p.read_bytes() for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))}
        for name in ("synth_receiver.tcl","pmw_receiver_synth.sv","channelizer_clock.xdc"):
            files["fpga/synthesis/"+name]=(ROOT/"fpga/synthesis"/name).read_bytes()
        for p in sorted(generated.iterdir()):
            if p.is_file():files["generated/"+p.name]=p.read_bytes()
        for name in ("RUN_VIVADO.ps1","RUN_VIVADO.cmd","RUN_VIVADO.sh","README.txt"):
            files[name]=(ROOT/"firmware/vivado_exchange"/name).read_bytes()
        config=json.loads(files["generated/profile.json"])
        manifest={"format":1,"scope":"standalone_receiver_not_board","revision":revision,"vivado":"2022.2",
                  "part":"xc7z010clg225-1","profile":profile,"profile_id":config["profile_id"],
                  "profile_sha256":config["profile_sha256"],"files":{k:hashlib.sha256(v).hexdigest() for k,v in sorted(files.items())}}
        if profile=="standard":manifest["hardware_channels"]=config["hardware_channels"]
        files["INPUT_SHA256SUMS"]=("".join(f"{digest}  {name}\n" for name,digest in sorted(manifest["files"].items()))).encode("ascii")
        files["INPUT_MANIFEST.json"]=(json.dumps(manifest,indent=2)+"\n").encode()
        with zipfile.ZipFile(output,"x",compression=zipfile.ZIP_DEFLATED) as z:
            for name,data in sorted(files.items()):
                entry=zipfile.ZipInfo(name,(2020,1,1,0,0,0));entry.compress_type=zipfile.ZIP_DEFLATED
                entry.external_attr=0o644<<16
                z.writestr(entry,data)
    return output
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--profile",choices=("standard","compact"),default="standard")
    p.add_argument("--standard-capacity",type=int,choices=(30,36),default=36)
    a=p.parse_args()
    print(package(a.out,a.profile,standard_capacity=a.standard_capacity))
