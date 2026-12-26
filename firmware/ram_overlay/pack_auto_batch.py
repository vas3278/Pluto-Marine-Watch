#!/usr/bin/env python3
"""RAM-only two-file hotfix on the exact Auto v2 image. No flash manifest."""
import argparse,gzip,json,re,stat,struct,zipfile,zlib
from pathlib import Path
from recover import fdt_images,sha
from pack_helpers import verify_dfu,raw_rows,record,replace_ramdisk
from pack_auto_v2 import archive,j,payload,check_dfu
ROOT=Path(__file__).resolve().parents[2]
BASE_ZIP_SHA='c111793edc036052925be4c0a9c8b1a173ba8ab92921bc2e4bf28b9ac3fcdaef'
BASE_DFU_SHA='5d0f4cbcc26503a140c2ad6edc5ccda5154a8f31cc0e4f86809c321d92257dcb'
BASE_DFU='pmw_area06_30_auto_ram.dfu'
NAME='pluto_pmw_area06_30_auto_batch_ram';DFU='pmw_area06_30_auto_batch_ram.dfu'
PATHS={'opt/pmw/pmw/fm_squelch.py':'6af13e8823447275030d09a1231e38361d98782704699ec5b80615d0b59c19d5',
       'opt/pmw/pmw/receiver_service.py':'538d65938b5ee571436c148d9f30d91768979de84c6c20ab2f2aa21afd598ac2'}
def build(base,out,revision):
    assert re.fullmatch('[0-9a-f]{40}',revision)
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
    for n,h in PATHS.items():
        assert sha(oldby[n][3])==h and oldby[n][3]!=changes[n];compile(changes[n],n,'exec')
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
    evidence=json.loads((ROOT/'firmware/ram_overlay/auto_batch_validation.json').read_bytes())
    assert evidence['physical_qualified'] is False
    man=oldman|dict(scope='Area06/30 Auto v2 PCM batched RAM only',runtime_revision=revision,prior_runtime_revision=oldman['runtime_revision'],
        original_dfu_sha256=BASE_DFU_SHA,dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_bytes=len(rebuilt),payload=payload(newparts),
        rootfs_verification=dict(original_entries=len(oldby),new_entries=len(newby),unchanged_raw_entries=len(oldby)-len(changes),exact_changed_paths=sorted(changes)),
        runtime_files=oldman['runtime_files']|{n:sha(v) for n,v in changes.items()},prior_verified_tests=oldman['verified_tests'],verified_tests=evidence,
        signoff='RAM ONLY; physical queue/voice/AIS stability required before flash; FPGA/kernel/DTB/all ELF unchanged')
    files=inputs|{DFU:dfu,'pluto_ram_loader.py':loader.encode(),'BUILD_MANIFEST.json':j(man),
                 'README_RU.md':(ROOT/'installation/11_AREA06_AUTO_BATCH_RAM.md').read_bytes()}
    assert 'FLASH_MANIFEST.json' not in files
    result=dict(ram=archive(out,NAME,files),dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_sha256=sha(rebuilt),fit_bytes=len(rebuilt),rootfs=man['rootfs_verification'])
    print(j(result).decode());return result
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--revision',required=True);a=p.parse_args();build(a.base,a.out,a.revision)
