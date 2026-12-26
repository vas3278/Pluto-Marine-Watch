"""Offline next bench packager; preserve all hardware payloads and checked RAM DFU identity."""
import argparse,gzip,hashlib,json,re,stat,struct,sys,zipfile,zlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from recover import fdt_images,newc,safe,sha
ROOT=Path(__file__).resolve().parent
W=ROOT.parent
NAME="pluto_pmw_area06_30_next_bench"
IMAGE="pmw_area06_30_next_ram.dfu"
OLD_ZIP_SHA="0c51302fe6988b53e06b7a517a89a2f617f9dcb52649d2d309786092b6576bd5"
OLD_DFU_SHA="7095e66ac028c8e45b02cc8cddbaa91dc842c822dd1c522c3658fac656e9f95e"
CAPTURE_LIB_SHA="9414c31a5bffebfd9387e918685793203947b4b40c140a0b5b146564bd019808"
def verify_dfu(dfu):
    assert dfu[-16:-4]==struct.pack("<HHHH3sB",0xffff,0xb673,0x0456,0x0100,b"UFD",16)
    assert struct.unpack("<I",dfu[-4:])[0]==zlib.crc32(dfu[:-4])^0xffffffff
    assert len(dfu)<=30*1024*1024
    return dfu[:-16]
def raw_rows(blob):
    off=0
    while off<len(blob):
        start=off; assert blob[off:off+6]==b"070701"
        nums=[int(blob[i:i+8],16) for i in range(off+6,off+110,8)]
        off+=110
        raw=blob[off:off+nums[11]];assert raw[-1:]==b"\0"
        name=raw[:-1].decode().removeprefix("./")
        off=(off+nums[11]+3)&~3
        data=blob[off:off+nums[6]];off=(off+nums[6]+3)&~3
        yield name,raw,nums,data,blob[start:off]
        if name=="TRAILER!!!":
            assert not blob[off:].strip(b"\0");break
def record(raw,nums,data):
    nums=nums[:];nums[6]=len(data);nums[11]=len(raw)
    head=b"070701"+b"".join(f"{n:08x}".encode() for n in nums)+raw
    return head+b"\0"*(-len(head)%4)+data+b"\0"*(-len(data)%4)
def replace_ramdisk(fit,new):
    h=list(struct.unpack_from(">10I",fit));off=h[2];stop=off+h[9];strings=h[3];strtab=fit[strings:strings+h[8]]
    out=[];path=[];changed=set()
    while off<stop:
        start=off;t=struct.unpack_from(">I",fit,off)[0];off+=4
        if t==1:
            end=fit.index(b"\0",off,stop);path.append(fit[off:end].decode());off=(end+4)&~3
        elif t==2:path.pop()
        elif t==3:
            n,no=struct.unpack_from(">II",fit,off);off+=8
            name=strtab[no:strtab.index(b"\0",no)].decode()
            off=(off+n+3)&~3
            key=tuple(path)+(name,)
            if key in (("","images","ramdisk@1","data"),("","images","ramdisk@1","hash@1","value")):
                data=new if name=="data" else hashlib.md5(new).digest()
                out.append(struct.pack(">III",3,len(data),no)+data+b"\0"*(-len(data)%4));changed.add(key);continue
        elif t==4:pass
        elif t==9:
            out.append(fit[start:off]);assert off==stop;break
        else:raise ValueError(t)
        out.append(fit[start:off])
    assert len(changed)==2 and not path and stop==strings
    structure=b"".join(out);delta=len(structure)-h[9]
    h[1]+=delta;h[3]+=delta;h[9]+=delta
    result=struct.pack(">10I",*h)+fit[40:h[2]]+structure+fit[strings:]
    assert len(result)==h[1]
    return result
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,required=True,help="frozen reviewed runtime tree")
    p.add_argument("--source-manifest",type=Path,required=True,help="explicit source paths/hashes to overlay")
    p.add_argument("--ais-lib",type=Path,required=True)
    p.add_argument("--ais-sha256",required=True)
    p.add_argument("--evidence",type=Path,required=True)
    p.add_argument("--output",type=Path,default=ROOT)
    a=p.parse_args()
    basezip=W.parent/"pluto_pmw_area06_30_sql_autostart.zip"
    assert sha(basezip.read_bytes())==OLD_ZIP_SHA
    recovered=W/"recovery/runtime-capture-960e712"
    oldmanifest=json.loads((W/"recovery/windows-loader-inputs/BUILD_MANIFEST.json").read_text())
    with zipfile.ZipFile(basezip) as z:
        old=z.read("pmw_area06_30_sql_autostart_ram.dfu");assert sha(old)==OLD_DFU_SHA
        loader_inputs={n:z.read(n) for n in z.namelist() if n!="pmw_area06_30_sql_autostart_ram.dfu"}
    fit=verify_dfu(old);parts=fdt_images(fit)
    assert {k:dict(bytes=len(v),sha256=sha(v)) for k,v in parts.items()}==oldmanifest["payload"]
    rows=list(raw_rows(gzip.decompress(parts["ramdisk@1"])));old_by={r[0]:r for r in rows}
    assert len(old_by)==len(rows)
    # First apply exact previous capture update to the base DFU (data already verified).
    changes={}
    perms={}
    capture_manifest=json.loads((W/"recovery/source-artifact-hashes.json").read_text())["capture_runtime"]
    for n,entry in capture_manifest.items():
        if not n.startswith("opt/pmw/"):continue
        path=recovered/n
        data=path.read_bytes();assert sha(data)==entry["sha256"],n
        if n not in old_by or data!=old_by[n][3]:
            changes[n]=data;perms[n]=stat.S_IMODE(path.stat().st_mode)
    capture="opt/pmw/pmw/libpmw_dma_ingest.so"
    assert sha(changes[capture])==CAPTURE_LIB_SHA
    # Next source manifest is explicit, never include tests, pycache or host ELF.
    manifest=json.loads(a.source_manifest.read_text())
    assert isinstance(manifest,dict) and manifest
    for name,want in sorted(manifest.items()):
        assert re.fullmatch(r"(pmw|tools|config|protocol)/[A-Za-z0-9_./-]+\.(py|html|js|json)",name),name
        assert safe(name)==name
        path=a.source/name;data=path.read_bytes();assert sha(data)==want,name
        dest="opt/pmw/"+name
        assert dest!=capture and dest!="opt/pmw/pmw/rx_only.py",dest
        baseline=recovered/dest
        if baseline.exists():assert data!=baseline.read_bytes(),dest
        changes[dest]=data;perms[dest]=0o644
    ais=a.ais_lib.read_bytes();assert sha(ais)==a.ais_sha256
    changes["opt/pmw/pmw/libpmw_ais_rx.so"]=ais;perms["opt/pmw/pmw/libpmw_ais_rx.so"]=0o755
    for n in ("pmw-bench-start","pmw-bench-stop","pmw-bench-status","pmw-bench-calibrate","pmw-bench-launch","pmw-bench-boot"):
        dest=("usr/libexec/" if n.endswith(("launch","boot")) else "usr/bin/")+n
        assert dest in old_by
        changes[dest]=(ROOT/"wrappers"/n).read_bytes();perms[dest]=0o755
    assert sha(changes[capture])==CAPTURE_LIB_SHA
    output=[];inode=max(r[2][0] for r in rows)
    for name,raw,nums,data,exact in rows:
        if name=="TRAILER!!!":
            for addition in sorted(changes.keys()-old_by.keys()):
                assert str(Path(addition).parent) in old_by
                inode+=1;vals=[inode,stat.S_IFREG|perms[addition],0,0,1,0,0,0,0,0,0,0,0]
                output.append(record(("./"+addition).encode()+b"\x00",vals,changes[addition]))
        if name in changes:
            assert stat.S_ISREG(nums[1]) and nums[2:4]==[0,0] and nums[4]==1 and stat.S_IMODE(nums[1])==perms[name],name
            exact=record(raw,nums,changes[name])
        output.append(exact)
    raw=b"".join(output);raw+=b"\0"*(-len(raw)%512)
    new_by={r[0]:r for r in raw_rows(raw)}
    assert set(new_by)==set(old_by)|set(changes)
    assert {n for n in old_by if old_by[n][-1]!=new_by[n][-1]}=={n for n in changes if n in old_by and old_by[n][3]!=changes[n]}
    assert all(new_by[n][3]==v for n,v in changes.items())
    assert new_by["opt/pmw/pmw/rx_only.py"][-1]==old_by["opt/pmw/pmw/rx_only.py"][-1]
    rebuilt=replace_ramdisk(fit,gzip.compress(raw,compresslevel=9,mtime=0))
    new_parts=fdt_images(rebuilt)
    assert set(new_parts)==set(parts) and [n for n in parts if parts[n]!=new_parts[n]]==["ramdisk@1"]
    suffix=old[-16:-4];dfu=rebuilt+suffix+struct.pack("<I",zlib.crc32(rebuilt+suffix)^0xffffffff)
    assert verify_dfu(dfu)==rebuilt
    loader=loader_inputs["pluto_ram_loader.py"].decode()
    for key,value in {"NAME":repr(IMAGE),"SIZE":str(len(dfu)),"SHA":repr(sha(dfu))}.items():
        loader,n=re.subn(rf"(?m)^{key} = .+$",f"{key} = {value}",loader);assert n==1
    compile(loader,"pluto_ram_loader.py","exec")
    evidence=json.loads(a.evidence.read_text())
    revised=oldmanifest|dict(
        scope="Area06/30 next RAM bench; reconstructed equivalent reviewed runtime",
        runtime_revision="source manifest SHA256 "+sha(a.source_manifest.read_bytes()),prior_runtime_revision=oldmanifest["runtime_revision"],
        original_dfu_sha256=OLD_DFU_SHA,dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_bytes=len(rebuilt),
        payload={k:dict(bytes=len(v),sha256=sha(v)) for k,v in new_parts.items()},
        rootfs_verification=dict(original_entries=len(old_by),new_entries=len(new_by),
                                 unchanged_raw_entries=sum(old_by[n][-1]==new_by[n][-1] for n in old_by),
                                 exact_changed_paths=sorted(changes)),
        runtime_files={n:sha(v) for n,v in changes.items()},
        verified_tests=evidence,signoff="Offline gates only; never flash; physical runtime/USB/RF qualification pending")
    package=a.output/NAME
    package.mkdir()
    contents=loader_inputs|{IMAGE:dfu,"pluto_ram_loader.py":loader.encode(),
        "BUILD_MANIFEST.json":(json.dumps(revised,indent=2,ensure_ascii=False)+"\n").encode(),
        "README_RU.md":(ROOT/"README_RU.md").read_bytes()}
    archive=a.output/(NAME+".zip")
    with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in sorted(contents.items()):
            path=package/safe(name);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            info=zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0));info.external_attr=(stat.S_IFREG|0o644)<<16
            z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None and set(z.namelist())==set(contents)
        assert all(z.read(n)==data for n,data in contents.items())
        assert not any(n.startswith(NAME+"/") for n in z.namelist())
    print(json.dumps(dict(zip=str(archive),zip_bytes=archive.stat().st_size,zip_sha256=sha(archive.read_bytes()),
                          dfu_sha256=sha(dfu),dfu_bytes=len(dfu),rootfs=revised["rootfs_verification"]),indent=2))
if __name__=="__main__":main()
