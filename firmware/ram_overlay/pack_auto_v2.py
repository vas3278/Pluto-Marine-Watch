#!/usr/bin/env python3
"""Build exact automatic-SQL RAM package and isolated flash candidate; offline only."""
import argparse,gzip,hashlib,json,re,stat,struct,sys,zipfile,zlib
from pathlib import Path
from recover import fdt_images,safe,sha
from pack_helpers import verify_dfu,raw_rows,record,replace_ramdisk
ROOT=Path(__file__).resolve().parents[2]
SOURCES=ROOT/'firmware/windows_ram_loader'
sys.path.insert(0,str(SOURCES))
from pluto_flash_tool import check_dfu
BASE_ZIP_SHA='aa0c770b3e5347f7a0683415e3402e5363ceb0aaee7c1af7611ebc6a13526bbc'
BASE_DFU_SHA='0cc0375b1c64d6f4ba698c9477be0329d7a12852efed92ec7042723c97430b66'
BASE_DFU='pmw_area06_30_full_ram.dfu'
CANDIDATE_SHA='c37836b44f65b6f478efb6c020eb4c2699609af5e511f27c856559433b150582'
COMMIT='1677fabade53fd5564dff345d57777a043f20486'
RAM_NAME='pluto_pmw_area06_30_auto_ram';RAM_DFU='pmw_area06_30_auto_ram.dfu'
FLASH_NAME='pluto_pmw_area06_30_auto_flash';FLASH_DFU='pmw_area06_30_auto_flash.dfu'
NATIVE='opt/pmw/pmw/libpmw_fm_sql.so'
ALLOWED={f'opt/pmw/pmw/{x}' for x in ('admin.html','admin_service.py','archive_control.py','audio_events.py','index.html','receiver_http.py','receiver_log.py','receiver_service.py','relative_map.js','fm_squelch.py','local_archive.py')}|{'opt/pmw/tools/pluto_runtime.py','usr/libexec/pmw-bench-launch'}
FROZEN={'opt/pmw/pmw/libpmw_dma_ingest.so':'9414c31a5bffebfd9387e918685793203947b4b40c140a0b5b146564bd019808',
        'opt/pmw/pmw/libpmw_ais_rx.so':'3f634ae939c27accedff59580ac61dbfe6c15471c399ad4aba7fc0056d036ab9',
        'opt/pmw/pmw/libpmw_dma_page_reader.so':'a440e3411851983a6bc868aa564118dc502456b88ad7bcf11f9d708352073754'}

def payload(parts):return {k:dict(bytes=len(v),sha256=sha(v)) for k,v in parts.items()}
def j(d):return (json.dumps(d,indent=2,ensure_ascii=False)+'\n').encode()
def archive(out,name,files):
    p=out/(name+'.zip');out.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(p,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for n,b in sorted(files.items()):
            assert safe(n)==n and not n.startswith(name+'/')
            info=zipfile.ZipInfo(n,date_time=(2026,1,1,0,0,0));info.external_attr=(stat.S_IFREG|0o644)<<16
            z.writestr(info,b,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(p) as z:assert z.testzip() is None and len(z.namelist())==len(files) and all(z.read(n)==b for n,b in files.items())
    return dict(name=p.name,bytes=p.stat().st_size,sha256=sha(p.read_bytes()))

def build(base,candidate,out):
    assert sha(base.read_bytes())==BASE_ZIP_SHA and sha(candidate.read_bytes())==CANDIDATE_SHA
    with zipfile.ZipFile(base) as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()));old=z.read(BASE_DFU);assert sha(old)==BASE_DFU_SHA;oldman=json.loads(z.read('BUILD_MANIFEST.json'))
        inputs={n:z.read(n) for n in z.namelist() if n!=BASE_DFU}
    fit=verify_dfu(old);parts=fdt_images(fit);assert payload(parts)==oldman['payload']
    rows=list(raw_rows(gzip.decompress(parts['ramdisk@1'])));oldby={r[0]:r for r in rows};assert len(oldby)==len(rows)==1473
    assert all(sha(oldby[n][3])==v for n,v in oldman['runtime_files'].items()) and all(sha(oldby[n][3])==v for n,v in FROZEN.items())
    with zipfile.ZipFile(candidate) as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))
        manifest=z.read('firmware/ram_overlay/NEXT_SOURCE_MANIFEST.json');assert manifest==(ROOT/'firmware/ram_overlay/NEXT_SOURCE_MANIFEST.json').read_bytes();m=json.loads(manifest)
        assert m['base_zip_sha256']==BASE_ZIP_SHA and m['base_dfu_sha256']==BASE_DFU_SHA
        assert {r['destination'].lstrip('/') for r in m['production_files'].values()}==ALLOWED
        assert json.loads(z.read('firmware/ram_overlay/next_overlay_manifest.json'))=={r['destination'].lstrip('/'):r['new_sha256'] for r in m['production_files'].values()}
        changes={};perms={}
        for src,r in m['production_files'].items():
            n=r['destination'].lstrip('/');data=z.read('overlay/'+n)
            assert safe(src)==src and safe(n)==n and data==(ROOT/src).read_bytes() and len(data)==r['bytes'] and sha(data)==r['new_sha256']
            assert (sha(oldby[n][3]) if n in oldby else None)==r['old_sha256'];assert n not in oldby or data!=oldby[n][3]
            if n.endswith('.py'):compile(data,n,'exec')
            perms[n]=0o755 if n=='usr/libexec/pmw-bench-launch' else 0o644;changes[n]=data
        native=m['native_companion'];assert native['abi']==2 and native['destination'].lstrip('/')==NATIVE and NATIVE not in oldby
        for key in ('source','build_script'):
            assert sha((ROOT/native[key]).read_bytes())==native[key+'_sha256']
        data=z.read('overlay/'+NATIVE);assert len(data)==native['bytes'] and sha(data)==native['tested_arm_elf_sha256']
        assert data[:7]==b'\x7fELF\x01\x01\x01' and struct.unpack_from('<HH',data,16)==(3,40) and struct.unpack_from('<I',data,36)[0]&0x400
        changes[NATIVE]=data;perms[NATIVE]=0o755;ev=json.loads(z.read('validation.json'));assert ev['source_commit']==COMMIT and ev['host_pass']==182 and ev['arm_pass']==12 and not ev['physical_qualified']
    output=[];inode=max(r[2][0] for r in rows)
    for name,raw,nums,data,exact in rows:
        if name=='TRAILER!!!':
            for addition in sorted(changes.keys()-oldby.keys()):
                assert str(Path(addition).parent) in oldby;inode+=1;vals=[inode,stat.S_IFREG|perms[addition],0,0,1,0,0,0,0,0,0,0,0]
                output.append(record(('./'+addition).encode()+b'\x00',vals,changes[addition]))
        if name in changes:
            assert stat.S_ISREG(nums[1]) and nums[2:4]==[0,0] and nums[4]==1 and stat.S_IMODE(nums[1])==perms[name],name
            exact=record(raw,nums,changes[name])
        output.append(exact)
    raw=b''.join(output);raw+=b'\0'*(-len(raw)%512);newby={r[0]:r for r in raw_rows(raw)}
    assert set(newby)==set(oldby)|set(changes);assert {n for n in oldby if oldby[n][-1]!=newby[n][-1]}==set(changes)&set(oldby);assert all(newby[n][3]==v for n,v in changes.items())
    assert all(newby[n][-1]==oldby[n][-1] for n in FROZEN)
    rebuilt=replace_ramdisk(fit,gzip.compress(raw,compresslevel=9,mtime=0));newparts=fdt_images(rebuilt)
    assert set(newparts)==set(parts) and [n for n in parts if parts[n]!=newparts[n]]==['ramdisk@1']
    suffix=old[-16:-4];dfu=rebuilt+suffix+struct.pack('<I',zlib.crc32(rebuilt+suffix)^0xffffffff)
    assert verify_dfu(dfu)==check_dfu(dfu)==rebuilt
    loader=inputs['pluto_ram_loader.py'].decode()
    for k,v in {'NAME':repr(RAM_DFU),'SIZE':str(len(dfu)),'SHA':repr(sha(dfu))}.items():
        loader,count=re.subn(rf'(?m)^{k} = .+$',f'{k} = {v}',loader);assert count==1
    compile(loader,'pluto_ram_loader.py','exec')
    flash_tool=(SOURCES/'pluto_flash_tool.py').read_bytes();compile(flash_tool,'pluto_flash_tool.py','exec')
    flash_cmd=(SOURCES/'Start_PMW_Flash_Tool.cmd').read_bytes()
    runtime=oldman['runtime_files']|{n:sha(v) for n,v in changes.items()}
    revised=oldman|dict(scope='Area06/30 FM auto v2 full RAM bench; offline validation only',runtime_revision=COMMIT,prior_runtime_revision=oldman['runtime_revision'],original_dfu_sha256=BASE_DFU_SHA,dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_bytes=len(rebuilt),payload=payload(newparts),rootfs_verification=dict(original_entries=len(oldby),new_entries=len(newby),unchanged_raw_entries=sum(oldby[n][-1]==newby[n][-1] for n in oldby),exact_changed_paths=sorted(changes)),runtime_files=runtime,prior_verified_tests=oldman['verified_tests'],verified_tests=ev|{'packaged_arm_qemu_pass':31},signoff='Offline gates; RAM first; physical qualification and backup required before flash. FPGA/kernel/DTB/boot unchanged',flash_tool=dict(sha256=sha(flash_tool),candidate_only=True,mock_tests_passed=14,physical_usb_tested=False))
    ram=inputs|{RAM_DFU:dfu,'pluto_ram_loader.py':loader.encode(),'BUILD_MANIFEST.json':j(revised),'README_RU.md':(ROOT/'installation/09_AREA06_AUTO_RAM.md').read_bytes(),'Start_PMW_Flash_Tool.cmd':flash_cmd,'pluto_flash_tool.py':flash_tool}
    assert all(BASE_DFU.encode() not in v for n,v in ram.items() if n.endswith(('.cmd','.py','.md')))
    flash={n:v for n,v in inputs.items() if n.startswith('vendor/')}
    flash|={FLASH_DFU:dfu,'pluto_ram_loader.py':loader.encode(),'pluto_flash_tool.py':flash_tool,'Start_PMW_Flash_Tool.cmd':flash_cmd,'FLASH_MANIFEST.json':j(dict(image=FLASH_DFU,bytes=len(dfu),sha256=sha(dfu),fit_bytes=len(rebuilt),fit_sha256=sha(rebuilt),source_commit=COMMIT,partition='firmware.dfu',physical_qualification=False)), 'BUILD_MANIFEST.json':j(revised),'README_RU.md':(ROOT/'installation/10_AREA06_FIRST_FLASH.md').read_bytes()}
    result=dict(ram=archive(out,RAM_NAME,ram),flash=archive(out,FLASH_NAME,flash),dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_bytes=len(rebuilt),fit_sha256=sha(rebuilt),available_flash_bytes=0x1e00000-len(rebuilt),rootfs=revised['rootfs_verification'])
    print(j(result).decode());return result
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();build(a.base,a.candidate,a.out)
