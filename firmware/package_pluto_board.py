"""Package the RX-only Pluto Vivado board run; not a flashable image."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import tempfile
import zipfile

from prepare_pmw_hdl import LOCK, ROOT, git, prepare_tree
from pmw_rx_only_bd import strip_stock_pluto_bd
from pmw.plan_builder import STANDARD_CAPACITIES

LAUNCHERS=("build_pmw_pluto.cmd","build_pmw_pluto.tcl","collect_pmw_pluto_reports.ps1")
HOOK = b"\n# PMW staged board integration (stock ADI checkout is unchanged).\n"
HOOK += b"source [file join [file dirname [info script]] pmw pmw_pluto_bd.tcl]\n"
README = """Pluto Marine Watch: RX-only full board Vivado input, not firmware.
Extract {archive_name} to the fresh folder C:/PMW/{stem}.
The folder name must match the ZIP basename without .zip.
Keep build_pmw_pluto.cmd at the root of that folder.
In Vivado 2022.2, paste this single line into the Tcl console:
  cd C:/PMW/{stem}; exec cmd.exe /c start build_pmw_pluto.cmd

The build uses pinned ADI HDL and recompiles the receiver from source.
Stock TX and duplicate streaming paths are removed in the staged design.
The board reports include hierarchical resource use before placement.
The standalone routed.dcp is reference evidence only; it is not a board bitstream.
Return PMW_Pluto_BOARD_REPORTS-*.zip whether the run passes or fails.
Do not flash an isolated .bit or .xsa. Linux/DT and recovery packaging come later.
"""

def readme_for_output(output):
    """Render a Tcl-safe, Windows-compatible archive and extraction name."""
    output=Path(output)
    stem=output.stem
    if (output.suffix.lower()!=".zip"
        or not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*",stem)
        or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]",stem.split(".")[0],re.I)):
        raise ValueError("use a Windows-safe board ZIP basename (letters, digits, dot, underscore or hyphen)")
    return README.format(archive_name=output.name,stem=stem)

def package(hdl,output, *, standard_capacity=30):
    readme=readme_for_output(output)
    output=Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    if git(ROOT,"status","--porcelain","--untracked-files=no"):
        raise ValueError("package a clean PMW commit")
    revision=git(ROOT,"rev-parse","HEAD")
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        bundle=Path(tmp)
        stage=prepare_tree(hdl,bundle/"hdl","standard",standard_capacity=standard_capacity)
        project=stage/"projects/pluto"
        bd=project/"system_bd.tcl"
        if HOOK.strip() in bd.read_bytes():
            raise ValueError("ADI source unexpectedly already contains the PMW hook")
        # Rewrite the staged copy only; the pinned upstream tree is untouched.
        bd.write_bytes(strip_stock_pluto_bd(bd.read_text(encoding="utf-8")).encode("utf-8")+HOOK)
        pmw_manifest=json.loads((project/"pmw/integration-manifest.json").read_bytes())
        if pmw_manifest["hardware_channels"]!=standard_capacity:
            raise ValueError("staged board and receiver capacities differ")
        dt_name="pmw_pluto_rx_only.dtsi"
        dt_data=(ROOT/"firmware"/dt_name).read_bytes()
        (project/"pmw"/dt_name).write_bytes(dt_data)
        pmw_manifest["files"][dt_name]=hashlib.sha256(dt_data).hexdigest()
        pmw_manifest["board_variant"]="rx_only"
        pmw_manifest["bd_hook_staged"]=True
        (project/"pmw/integration-manifest.json").write_text(json.dumps(pmw_manifest,indent=2)+"\n",encoding="utf-8")
        for name in LAUNCHERS:
            data=(ROOT/"firmware"/name).read_bytes()
            if name.endswith((".cmd",".ps1")):
                data=data.replace(b"\r\n",b"\n").replace(b"\n",b"\r\n")
            (bundle/name).write_bytes(data)
        (bundle/"README.txt").write_text(readme,encoding="ascii")
        files={p.relative_to(bundle).as_posix():p for p in sorted(bundle.rglob("*")) if p.is_file()}
        hashes={name:hashlib.sha256(p.read_bytes()).hexdigest() for name,p in files.items()}
        manifest=dict(format=1,scope="full_pluto_board_vivado_input_not_flashable",
                      revision=revision,part="xc7z010clg225-1",core_clock_mhz=100,
                      board_variant="rx_only",
                      upstream_hdl=LOCK["submodules"]["hdl"],vivado=LOCK["vivado"],
                      profile=pmw_manifest["profile"],
                      hardware_channels=pmw_manifest["hardware_channels"],
                      hardware_iq_channels=pmw_manifest["hardware_iq_channels"],
                      profile_id=pmw_manifest["profile_id"],profile_sha256=pmw_manifest["profile_sha256"],
                      vivado_validated=False,files=hashes)
        # Write the archive in temporary storage and publish only after close.
        archive=bundle/"board-input.zip"
        with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED) as z:
            for name,path in files.items():
                z.writestr(name,path.read_bytes())
            z.writestr("BOARD_INPUT_MANIFEST.json",json.dumps(manifest,indent=2)+"\n")
            z.writestr("BOARD_INPUT_SHA256SUMS","".join(f"{h}  {n}\n" for n,h in hashes.items()))
        if output.exists():
            raise FileExistsError(output)
        archive.rename(output)
    return output

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--hdl",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--standard-capacity",type=int,choices=STANDARD_CAPACITIES,default=30)
    a=p.parse_args()
    print(package(a.hdl,a.out,standard_capacity=a.standard_capacity))
