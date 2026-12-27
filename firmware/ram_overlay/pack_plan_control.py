#!/usr/bin/env python3
"""Exact explicit Area06/30 plan-control RAM overlay, no USB or flash writes."""
import argparse,gzip,json,re,stat,struct,subprocess,zipfile,zlib
from pathlib import Path
from recover import fdt_images,safe,sha
from pack_helpers import verify_dfu,raw_rows,record,replace_ramdisk
from pack_auto_v2 import archive,j,payload,check_dfu
ROOT=Path(__file__).resolve().parents[2]
BASE_ZIP_SHA='696aa77fa361399e23330d9a011def278a62d2c529cccf870e761ae94b55a5cb'
BASE_DFU_SHA='c8bc5e273b60d068e41d5b4fbe88d09283b7ee8ebe319939cd091cd065409dea'
BASE_DFU='pmw_area06_30_live_scheduler_ram.dfu'
NAME='pluto_pmw_area06_30_plan_control_ram';DFU='pmw_area06_30_plan_control_ram.dfu'
NATIVE='opt/pmw/pmw/libpmw_ais_rx.so'


def repo_bytes(rev,path):
    return subprocess.check_output(['git','-C',str(ROOT),'show',rev+':'+path])


def build(base,out,manifest,native=None):
    ev=json.loads(manifest.read_bytes());rev=ev['source_commit'];tree=ev['runtime_tree']
    assert re.fullmatch('[a-f0-9]{40}',rev) and subprocess.check_output(['git','-C',str(ROOT),'rev-parse',rev+'^{tree}'],text=True).strip()==tree
    assert ev['physical_qualified'] is False and ev['base_zip_sha256']==BASE_ZIP_SHA and ev['base_dfu_sha256']==BASE_DFU_SHA
    assert sha(base.read_bytes())==BASE_ZIP_SHA
    with zipfile.ZipFile(base) as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist())) and 'FLASH_MANIFEST.json' not in z.namelist()
        old=z.read(BASE_DFU);assert sha(old)==BASE_DFU_SHA
        inputs={n:z.read(n) for n in z.namelist() if n!=BASE_DFU}
    oldman=json.loads(inputs['BUILD_MANIFEST.json']);fit=verify_dfu(old);parts=fdt_images(fit)
    assert payload(parts)==oldman['payload']
    rows=list(raw_rows(gzip.decompress(parts['ramdisk@1'])));oldby={r[0]:r for r in rows}
    assert len(rows)==len(oldby)==1476 and all(sha(oldby[n][3])==v for n,v in oldman['runtime_files'].items())
    changes={};perms={}
    for path,spec in ev['runtime_paths'].items():
        assert safe(path)==path and safe(spec['source'])==spec['source']
        if path==NATIVE:
            assert native is not None and spec['source']=='arm/ais_rx/pmw_ais_rx.c'
            data=native.read_bytes();assert data[:7]==b'\x7fELF\x01\x01\x01' and struct.unpack_from('<HH',data,16)==(3,40) and struct.unpack_from('<I',data,36)[0]&0x400
            assert sha(repo_bytes(rev,spec['source']))==spec['source_sha256'];assert sha(repo_bytes(rev,'arm/ais_rx/build.sh'))==spec['build_sha256']
            mode=0o755
        else:
            allowed=re.fullmatch(r'opt/pmw/(pmw|tools|config)/[A-Za-z0-9_./-]+\.(py|html|js|json)',path)
            launch=path=='usr/libexec/pmw-bench-launch'
            assert allowed or launch,path
            assert path!='opt/pmw/pmw/rx_only.py'
            source=path.removeprefix('opt/pmw/') if allowed else 'firmware/runtime-overlay/'+path
            assert source==spec['source'];data=repo_bytes(rev,source);assert data==(ROOT/source).read_bytes()
            mode=0o755 if launch else 0o644
            if path.endswith('.py'):compile(data,path,'exec')
            if path.endswith('.js'):subprocess.run(['node','--check',str(ROOT/source)],check=True)
            if path.endswith('.json'):json.loads(data)
        assert sha(data)==spec['new_sha256'] and len(data)==spec['bytes']
        assert (sha(oldby[path][3]) if path in oldby else None)==spec['old_sha256']
        assert path not in oldby or data!=oldby[path][3]
        if path in oldby:
            nums=oldby[path][2];assert stat.S_ISREG(nums[1]) and stat.S_IMODE(nums[1])==mode and nums[2:4]==[0,0] and nums[4]==1
        else:assert str(Path(path).parent) in oldby and stat.S_ISDIR(oldby[str(Path(path).parent)][2][1])
        changes[path]=data;perms[path]=mode
    assert changes and ((NATIVE in changes)==(native is not None))
    output=[];inode=max(r[2][0] for r in rows)
    for name,raw,nums,data,exact in rows:
        if name=='TRAILER!!!':
            for addition in sorted(changes.keys()-oldby.keys()):
                inode+=1;vals=[inode,stat.S_IFREG|perms[addition],0,0,1,0,0,0,0,0,0,0,0]
                output.append(record(('./'+addition).encode()+b'\x00',vals,changes[addition]))
        if name in changes:exact=record(raw,nums,changes[name])
        output.append(exact)
    raw=b''.join(output);raw+=b'\0'*(-len(raw)%512);newby={r[0]:r for r in raw_rows(raw)}
    assert set(newby)==set(oldby)|set(changes)
    assert {n for n in oldby if oldby[n][-1]!=newby[n][-1]}==set(changes)&set(oldby)
    assert all(newby[n][3]==v for n,v in changes.items())
    rebuilt=replace_ramdisk(fit,gzip.compress(raw,compresslevel=9,mtime=0));newparts=fdt_images(rebuilt)
    assert set(parts)==set(newparts) and [n for n in parts if parts[n]!=newparts[n]]==['ramdisk@1']
    suffix=old[-16:-4];dfu=rebuilt+suffix+struct.pack('<I',zlib.crc32(rebuilt+suffix)^0xffffffff)
    assert verify_dfu(dfu)==check_dfu(dfu)==rebuilt
    loader=inputs['pluto_ram_loader.py'].decode()
    for k,v in {'NAME':repr(DFU),'SIZE':str(len(dfu)),'SHA':repr(sha(dfu))}.items():
        loader,count=re.subn(rf'(?m)^{k} = .+$',f'{k} = {v}',loader);assert count==1
    compile(loader,'pluto_ram_loader.py','exec')
    flash_tool=repo_bytes(rev,'firmware/windows_ram_loader/pluto_flash_tool.py');compile(flash_tool,'pluto_flash_tool.py','exec')
    man=oldman|dict(scope='Area06/30 plan-control RAM only',runtime_revision=rev,runtime_tree=tree,prior_runtime_revision=oldman['runtime_revision'],
        original_dfu_sha256=BASE_DFU_SHA,dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_bytes=len(rebuilt),payload=payload(newparts),
        rootfs_verification=dict(original_entries=len(oldby),new_entries=len(newby),unchanged_raw_entries=sum(oldby[n][-1]==newby[n][-1] for n in oldby),exact_changed_paths=sorted(changes)),
        runtime_files=oldman['runtime_files']|{n:sha(v) for n,v in changes.items()},prior_verified_tests=oldman['verified_tests'],verified_tests=ev,
        signoff='RAM ONLY; physical plan activation, per-route control, RX and backup verification required before flash; FPGA/kernel/DTB unchanged')
    files=inputs|{DFU:dfu,'pluto_ram_loader.py':loader.encode(),'BUILD_MANIFEST.json':j(man),'pluto_flash_tool.py':flash_tool,
                 'README_RU.md':repo_bytes(rev,'installation/16_AREA06_PLAN_CONTROL_RAM.md')}
    assert 'FLASH_MANIFEST.json' not in files
    result=dict(ram=archive(out,NAME,files),dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_sha256=sha(rebuilt),fit_bytes=len(rebuilt),rootfs=man['rootfs_verification'])
    print(j(result).decode());return result
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--native',type=Path);a=p.parse_args();build(a.base,a.out,a.manifest,a.native)
