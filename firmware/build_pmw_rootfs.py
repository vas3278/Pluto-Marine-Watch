"""Configure and build a PMW userspace-only rootfs against the pinned ADI Buildroot.

Does not build, flash or publish a complete firmware image.
"""
import argparse
import json
import gzip
import hashlib
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
LOCK=json.loads((ROOT/"firmware/upstream-lock.json").read_text())
EXTERNAL=ROOT/"firmware/buildroot-external"
def run(*args):
    subprocess.run([str(x) for x in args],check=True)
def capture(*args):
    return subprocess.check_output([str(x) for x in args],text=True).strip()
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--adi",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--configure-only",action="store_true")
    a=p.parse_args()
    adi=a.adi.resolve(strict=True);br=adi/"buildroot";out=a.output.resolve()
    if not 1<=a.jobs<=32:p.error("jobs must be 1..32")
    for tree,expected in ((adi,LOCK["commit"]),(br,LOCK["submodules"]["buildroot"])):
        if capture("git","-C",tree,"rev-parse","HEAD")!=expected:raise RuntimeError("revision mismatch: "+str(tree))
        if capture("git","-C",tree,"status","--porcelain","--untracked-files=no","--ignore-submodules=all"):raise RuntimeError("dirty upstream tree: "+str(tree))
    if out==adi or adi in out.parents:raise RuntimeError("use an output directory outside the ADI checkout")
    if out.exists() and any(out.iterdir()):raise RuntimeError("use a new empty output directory")
    out.mkdir(parents=True,exist_ok=True)
    make=("make","-C",br,"O="+str(out),"BR2_EXTERNAL="+str(EXTERNAL))
    run(*make,"zynq_pluto_defconfig")
    cfg=out/".config"
    lines=cfg.read_text().splitlines()
    symbols=("BR2_PACKAGE_PMW_RUNTIME","BR2_ROOTFS_POST_BUILD_SCRIPT")
    lines=[line for line in lines if not any(line.startswith(sym+"=") or line=="# "+sym+" is not set" for sym in symbols)]
    cfg.write_text("\n".join(lines+["BR2_PACKAGE_PMW_RUNTIME=y",'BR2_ROOTFS_POST_BUILD_SCRIPT=""'])+"\n")
    run(*make,"olddefconfig")
    configured=set(cfg.read_text().splitlines())
    for sym in ("BR2_PACKAGE_PMW_RUNTIME","BR2_PACKAGE_PYTHON3","BR2_PACKAGE_PYTHON3_SQLITE","BR2_PACKAGE_SQLITE","BR2_PACKAGE_PYTHON3_ZLIB"):
        if sym+"=y" not in configured:raise RuntimeError("required configuration not enabled: "+sym)
    if 'BR2_ROOTFS_POST_BUILD_SCRIPT=""' not in configured:raise RuntimeError("standalone rootfs must omit ADI board packaging")
    print("PMW runtime configuration verified; board post-build intentionally disabled")
    if a.configure_only:return
    run(*make,"-j"+str(a.jobs),"BUSYBOX_CONFIG_FILE="+str(br/"board/pluto/busybox-1.25.0.config"),"all")
    run(*make,"legal-info")
    target=out/"target"
    for path in ("usr/bin/python3","usr/bin/pmw-runtime","opt/pmw/pmw/index.html","opt/pmw/pmw/receiver_service.py"):
        if not (target/path).exists():raise RuntimeError("missing target file: "+path)
    image=out/"images/rootfs.cpio.gz"
    if not image.is_file():raise RuntimeError("missing rootfs image")
    unpacked=0
    with gzip.open(image,"rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""):unpacked+=len(chunk)
    partition=30*1024*1024
    report=dict(kind="PMW_USERSPACE_ONLY_NOT_FLASHABLE",board_post_build=False,rootfs=str(image),
                compressed_bytes=image.stat().st_size,uncompressed_cpio_bytes=unpacked,
                sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
                firmware_partition_bytes=partition,
                remaining_for_kernel_fpga_fit_bytes=partition-image.stat().st_size,
                ram_nominal_bytes=512*1024*1024,
                full_image_fit_verified=False)
    (out/"pmw-rootfs-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    if image.stat().st_size>=partition:raise RuntimeError("rootfs alone exceeds firmware partition")
if __name__=="__main__":main()
