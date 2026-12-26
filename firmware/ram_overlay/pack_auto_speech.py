#!/usr/bin/env python3
"""RAM-only speech and selected-live fixes on exact Auto Batch image. No flash manifest."""
import argparse,gzip,json,re,stat,struct,subprocess,zipfile,zlib
from pathlib import Path
from recover import fdt_images,sha
from pack_helpers import verify_dfu,raw_rows,record,replace_ramdisk
from pack_auto_v2 import archive,j,payload,check_dfu
ROOT=Path(__file__).resolve().parents[2]
BASE_ZIP_SHA='31e38c01a99c1b80120d5483236d3e8d4c1698b2dec416a271444fd347e83d98'
BASE_DFU_SHA='eb8688ed03f84079a8b6ed596066515a06696a7bee7393d98f4550ad2951c943'
BASE_DFU='pmw_area06_30_auto_batch_ram.dfu'
NAME='pluto_pmw_area06_30_auto_speech_ram';DFU='pmw_area06_30_auto_speech_ram.dfu'
NATIVE='opt/pmw/pmw/libpmw_fm_sql.so'
COMMIT='d9cb8e1744854f6599354f0607df2e0e6878741b'
TREE='8510db0cff44f9ba025e774b5969b2e050db5b1a'
PATHS={'opt/pmw/pmw/admin.html': '496a8b1c15d68bf25297c1e78d86cfcdd853861eef998c0f7b26efd19e1a1155', 'opt/pmw/pmw/audio_archive.py': '8557a6a5adce409aee050062f50318948ac777323885f8ac5011d83d9bc51643', 'opt/pmw/pmw/audio_events.py': '5e68724ffb5f3dcad9a882b63a0917154359b1ee74f839b7acdb72e2414548a3', 'opt/pmw/pmw/audio_presentation.js': 'c850a89fa839b772c3788876eb7b7d79e3103ff9c89b61b51ce5f468df92d21b', 'opt/pmw/pmw/fm_squelch.py': '2baa05cdb9f49bc45508918fb6797612f273852a730d8cc34860237caa6799cf', 'opt/pmw/pmw/index.html': '5d4f9e5e37a311a87775ce219c7c45544d7bb874ca478c65a48e751a1132fdbd', 'opt/pmw/pmw/local_archive.py': 'f0b262a048b700a8577451fc135579704771d8129126298f610e4b7f0f56802f', 'opt/pmw/pmw/receiver_service.py': '6d0b8e7f174df587fa79124dd075099c941ae6c5ad0a34f7c4c96d13c762eb44', 'opt/pmw/pmw/receiver_http.py': 'f09089083c542d1dc29b36c36ef72bb2532aab1f19cc1e5dc4085004e252c67b', 'opt/pmw/pmw/live_audio.py': '019c9401f4ab399771663816bbd0c8390c1a11779dc794a9ddf7642c7b55b9dc', 'opt/pmw/pmw/live_listen.js': '51d0f5bdc2e7087992429298d3f241074a70deb939433b94e660470e3dbba72b', 'opt/pmw/pmw/libpmw_fm_sql.so': '64b532732c63942b31881fdf1510d7a9eb4959b40f3f31970cbde084692ef716'}
def build(base,out,revision,native):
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
    evidence=json.loads((ROOT/'firmware/ram_overlay/auto_speech_validation.json').read_bytes())
    assert evidence['physical_qualified'] is False and evidence['abi']==3
    meta=evidence['native_companion']
    assert sha((ROOT/meta['source']).read_bytes())==meta['source_sha256'] and sha((ROOT/'arm/fm_sql/build.sh').read_bytes())==meta['build_script_sha256']
    changes={n:(ROOT/n.removeprefix('opt/pmw/')).read_bytes() for n in PATHS if n!=NATIVE}
    assert all(subprocess.check_output(['git','-C',str(ROOT),'show',revision+':'+n.removeprefix('opt/pmw/')])==v for n,v in changes.items())
    data=native.read_bytes();assert len(data)==meta['bytes'] and sha(data)==meta['tested_arm_elf_sha256']
    assert data[:7]==b'\x7fELF\x01\x01\x01' and struct.unpack_from('<HH',data,16)==(3,40) and struct.unpack_from('<I',data,36)[0]&0x400
    changes[NATIVE]=data
    for n,h in PATHS.items():
        assert sha(oldby[n][3])==h and oldby[n][3]!=changes[n]
        if n.endswith('.py'):compile(changes[n],n,'exec')
        if n.endswith('.js'):subprocess.run(['node','--check',str(ROOT/n.removeprefix('opt/pmw/'))],check=True)
    output=[]
    for n,raw,nums,data,exact in rows:
        if n in changes:
            assert stat.S_ISREG(nums[1]) and stat.S_IMODE(nums[1])==(0o755 if n==NATIVE else 0o644) and nums[2:4]==[0,0] and nums[4]==1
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
    man=oldman|dict(scope='Area06/30 Auto Speech ABI3, selected live RAM only',runtime_revision=revision,runtime_tree=TREE,prior_runtime_revision=oldman['runtime_revision'],
        original_dfu_sha256=BASE_DFU_SHA,dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_bytes=len(rebuilt),payload=payload(newparts),
        rootfs_verification=dict(original_entries=len(oldby),new_entries=len(newby),unchanged_raw_entries=len(oldby)-len(changes),exact_changed_paths=sorted(changes)),
        runtime_files=oldman['runtime_files']|{n:sha(v) for n,v in changes.items()},prior_verified_tests=oldman['verified_tests'],verified_tests=evidence,
        signoff='RAM ONLY; physical queue/voice/AIS stability required before flash; FPGA/kernel/DTB/native DMA/AIS unchanged; only FM SQL ELF replaced')
    files=inputs|{DFU:dfu,'pluto_ram_loader.py':loader.encode(),'BUILD_MANIFEST.json':j(man),
                 'README_RU.md':(ROOT/'installation/12_AREA06_AUTO_SPEECH_RAM.md').read_bytes()}
    assert 'FLASH_MANIFEST.json' not in files
    result=dict(ram=archive(out,NAME,files),dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_sha256=sha(rebuilt),fit_bytes=len(rebuilt),rootfs=man['rootfs_verification'])
    print(j(result).decode());return result
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--revision',required=True);p.add_argument('--native',type=Path,required=True);a=p.parse_args();build(a.base,a.out,a.revision,a.native)
