#!/usr/bin/env python3
"""RAM-only browser scheduler overlay on exact Live Monitor. No flash manifest."""
import argparse,gzip,json,re,stat,struct,subprocess,zipfile,zlib
from pathlib import Path
from recover import fdt_images,sha
from pack_helpers import verify_dfu,raw_rows,record,replace_ramdisk
from pack_auto_v2 import archive,j,payload,check_dfu
ROOT=Path(__file__).resolve().parents[2]
BASE_ZIP_SHA='2bfc7bc239b21028866bf0c8e4c789777c95cd1fc5aa8415f38d9013920d6695'
BASE_DFU_SHA='87dda5ec25791bf7ae4237fc410dcdbc8d4717e6028f761b0c128c03c9cb4396'
BASE_DFU='pmw_area06_30_live_monitor_ram.dfu'
NAME='pluto_pmw_area06_30_live_scheduler_ram';DFU='pmw_area06_30_live_scheduler_ram.dfu'
COMMIT='2d39eef98806e6fad0204ac857cc14aaf62cfc59'
TREE='a24a8a625e8a5a8056a4a4a529665c2683bd4f6e'
PATHS={'opt/pmw/pmw/live_listen.js':'f0ebcb82216901e65ee2c8b8680f32d1a83e7626168189f4c5be1efc3c9d3480'}
def build(base,out,revision):
    assert revision==COMMIT
    assert subprocess.check_output(['git','-C',str(ROOT),'rev-parse',revision+'^{tree}'],text=True).strip()==TREE
    assert sha(base.read_bytes())==BASE_ZIP_SHA
    with zipfile.ZipFile(base) as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist())) and 'FLASH_MANIFEST.json' not in z.namelist()
        old=z.read(BASE_DFU);assert sha(old)==BASE_DFU_SHA
        inputs={n:z.read(n) for n in z.namelist() if n!=BASE_DFU}
    oldman=json.loads(inputs['BUILD_MANIFEST.json']);fit=verify_dfu(old);parts=fdt_images(fit)
    assert payload(parts)==oldman['payload']
    rows=list(raw_rows(gzip.decompress(parts['ramdisk@1'])));oldby={r[0]:r for r in rows}
    assert len(rows)==len(oldby)==1476
    assert all(sha(oldby[n][3])==v for n,v in oldman['runtime_files'].items())
    changes={n:(ROOT/n.removeprefix('opt/pmw/')).read_bytes() for n in PATHS}
    assert all(subprocess.check_output(['git','-C',str(ROOT),'show',revision+':'+n.removeprefix('opt/pmw/')])==v for n,v in changes.items())
    for n,h in PATHS.items():
        assert sha(oldby[n][3])==h and oldby[n][3]!=changes[n]
        if n.endswith('.py'):compile(changes[n],n,'exec')
        if n.endswith('.js'):subprocess.run(['node','--check',str(ROOT/n.removeprefix('opt/pmw/'))],check=True)
    output=[]
    for n,raw,nums,data,exact in rows:
        if n in changes:
            assert stat.S_ISREG(nums[1]) and stat.S_IMODE(nums[1])==0o644 and nums[2:4]==[0,0] and nums[4]==1
            exact=record(raw,nums,changes[n])
        output.append(exact)
    raw=b''.join(output);raw+=b'\0'*(-len(raw)%512);newby={r[0]:r for r in raw_rows(raw)}
    assert set(newby)==set(oldby) and {n for n in oldby if oldby[n][-1]!=newby[n][-1]}==set(changes)
    assert all(newby[n][3]==v for n,v in changes.items())
    rebuilt=replace_ramdisk(fit,gzip.compress(raw,compresslevel=9,mtime=0));newparts=fdt_images(rebuilt)
    assert set(parts)==set(newparts) and [n for n in parts if parts[n]!=newparts[n]]==['ramdisk@1']
    suffix=old[-16:-4];dfu=rebuilt+suffix+struct.pack('<I',zlib.crc32(rebuilt+suffix)^0xffffffff)
    assert verify_dfu(dfu)==check_dfu(dfu)==rebuilt
    loader=inputs['pluto_ram_loader.py'].decode()
    for k,v in {'NAME':repr(DFU),'SIZE':str(len(dfu)),'SHA':repr(sha(dfu))}.items():
        loader,count=re.subn(rf'(?m)^{k} = .+$',f'{k} = {v}',loader);assert count==1
    compile(loader,'pluto_ram_loader.py','exec')
    evidence=json.loads((ROOT/'firmware/ram_overlay/live_scheduler_validation.json').read_bytes())
    assert evidence['physical_qualified'] is False and set(evidence['runtime_paths'])=={n.removeprefix('opt/pmw/') for n in PATHS} and evidence['base_zip_sha256']==BASE_ZIP_SHA and evidence['base_dfu_sha256']==BASE_DFU_SHA
    man=oldman|dict(scope='Area06/30 live scheduler RAM only',runtime_revision=revision,runtime_tree=TREE,prior_runtime_revision=oldman['runtime_revision'],
        original_dfu_sha256=BASE_DFU_SHA,dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_bytes=len(rebuilt),payload=payload(newparts),
        rootfs_verification=dict(original_entries=len(oldby),new_entries=len(newby),unchanged_raw_entries=len(oldby)-len(changes),exact_changed_paths=sorted(changes)),
        runtime_files=oldman['runtime_files']|{n:sha(v) for n,v in changes.items()},prior_verified_tests=oldman['verified_tests'],verified_tests=evidence,
        signoff='RAM ONLY; physical queue/voice/AIS stability required before flash; FPGA/kernel/DTB/all ELF unchanged')
    files=inputs|{DFU:dfu,'pluto_ram_loader.py':loader.encode(),'BUILD_MANIFEST.json':j(man),
                 'README_RU.md':(ROOT/'installation/14_AREA06_LIVE_SCHEDULER_RAM.md').read_bytes()}
    assert 'FLASH_MANIFEST.json' not in files
    result=dict(ram=archive(out,NAME,files),dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_sha256=sha(rebuilt),fit_bytes=len(rebuilt),rootfs=man['rootfs_verification'])
    print(j(result).decode());return result
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--revision',required=True);a=p.parse_args();build(a.base,a.out,a.revision)
