"""Export a separate, pinned ADI HDL source tree with PMW integration inputs.
Does not invoke Vivado, modify upstream, or produce a flashable image.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
LOCK=json.loads((ROOT/"firmware/upstream-lock.json").read_text())

def git(tree,*args):
    return subprocess.check_output(["git","-C",str(tree),*args],text=True).strip()

def prepare_tree(hdl,output,profile):
    hdl=Path(hdl).resolve(strict=True)
    output=Path(output).resolve()
    if output.exists() or hdl in output.parents or ROOT in output.parents:
        raise ValueError("use a new output directory outside upstream and PMW")
    if git(hdl,"rev-parse","HEAD")!=LOCK["submodules"]["hdl"]:
        raise ValueError("unexpected HDL revision")
    if git(hdl,"status","--porcelain","--untracked-files=no"):
        raise ValueError("dirty upstream tracked sources")
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage=Path(tmp)/"hdl"
        stage.mkdir()
        archive=Path(tmp)/"upstream.zip"
        subprocess.run(["git","-C",str(hdl),"archive","--format=zip","-o",str(archive),"HEAD"],check=True)
        with zipfile.ZipFile(archive) as source:
            source.extractall(stage)
        project=stage/"projects/pluto"
        pmw=project/"pmw"
        pmw.mkdir()
        for source in sorted((ROOT/"fpga/rtl").glob("*.sv")):
            shutil.copyfile(source,pmw/source.name)
        shutil.copyfile(ROOT/"fpga/synthesis/pmw_pluto_rx.sv",pmw/"pmw_pluto_rx.sv")
        shutil.copyfile(ROOT/"firmware/pmw_pluto_bd.tcl",pmw/"pmw_pluto_bd.tcl")
        subprocess.run([sys.executable,str(ROOT/"fpga/synthesis/prepare_channelizer.py"),str(pmw),"--profile",profile],check=True)
        manifest=json.loads((pmw/"profile.json").read_text())
        record={"upstream_hdl":LOCK["submodules"]["hdl"],"vivado":LOCK["vivado"],
                "profile_id":manifest["profile_id"],"profile_sha256":manifest["profile_sha256"],
                "bd_hook_applied":False,"vivado_validated":False,"files":{
                    p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(pmw.iterdir()) if p.is_file()}}
        (pmw/"integration-manifest.json").write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
        stage.rename(output)
    return output

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--hdl",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--profile",choices=("standard","compact"),default="standard")
    a=p.parse_args()
    print(prepare_tree(a.hdl,a.output,a.profile))
