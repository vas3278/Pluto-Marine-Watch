#!/usr/bin/env python3
"""Repack previous verified RAM DFU with an explicitly reviewed userspace overlay.
No device access; FPGA, kernel, DTBs, every other CPIO record and all vendor files unchanged.
"""
import argparse,gzip,hashlib,json,re,stat,struct,zipfile,zlib
from pathlib import Path
from recover import fdt_images,safe,sha
from pack_helpers import verify_dfu,raw_rows,record,replace_ramdisk
NAME='pluto_pmw_area06_30_full_bench'
IMAGE='pmw_area06_30_full_ram.dfu'
OLD_ZIP_SHA='57aff7052564482bb4d9cde171b18448be0686c3da843545bd45af5f6bd1af89'
OLD_DFU_SHA='ad4c524e2e2728041385ea545a69b72885c83c4ff26fceb3a6e9aef87b7aec39'
DMA_SHA='9414c31a5bffebfd9387e918685793203947b4b40c140a0b5b146564bd019808'
AIS_PATH='opt/pmw/pmw/libpmw_ais_rx.so'
DMA_PATH='opt/pmw/pmw/libpmw_dma_ingest.so'
def payload_manifest(parts):return {k:dict(bytes=len(v),sha256=sha(v)) for k,v in parts.items()}
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--overlay',type=Path,required=True);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--evidence',type=Path,required=True);p.add_argument('--readme',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 assert sha(a.base.read_bytes())==OLD_ZIP_SHA
 with zipfile.ZipFile(a.base) as z:
  assert z.testzip() is None
  old=z.read('pmw_area06_30_ais_ram.dfu');assert sha(old)==OLD_DFU_SHA
  oldmanifest=json.loads(z.read('BUILD_MANIFEST.json'))
  inputs={n:z.read(n) for n in z.namelist() if n!='pmw_area06_30_ais_ram.dfu'}
 fit=verify_dfu(old);parts=fdt_images(fit);assert payload_manifest(parts)==oldmanifest['payload']
 rows=list(raw_rows(gzip.decompress(parts['ramdisk@1'])));oldby={r[0]:r for r in rows};assert len(oldby)==len(rows)
 assert all(sha(oldby[n][3])==v for n,v in oldmanifest['runtime_files'].items())
 assert sha(oldby[DMA_PATH][3])==DMA_SHA
 assert sha(oldby[AIS_PATH][3])=='3f634ae939c27accedff59580ac61dbfe6c15471c399ad4aba7fc0056d036ab9'
 assert sha(oldby['opt/pmw/pmw/libpmw_dma_page_reader.so'][3])=='a440e3411851983a6bc868aa564118dc502456b88ad7bcf11f9d708352073754'
 man=json.loads(a.manifest.read_text());assert man and all(safe(n)==n for n in man)
 changes={};perms={};
 for n,want in man.items():
  assert re.fullmatch(r'opt/pmw/pmw/[A-Za-z0-9_./-]+\.(py|html|js|json)',n) or n==AIS_PATH,n
  assert n not in (DMA_PATH,'opt/pmw/pmw/rx_only.py'),n
  data=(a.overlay/n).read_bytes();assert sha(data)==want,n
  assert n not in oldby or data!=oldby[n][3],n
  if n==AIS_PATH:
   assert data[:7]==b'\x7fELF\x01\x01\x01' and struct.unpack_from('<H',data,18)[0]==40 and struct.unpack_from('<H',data,16)[0]==3
   assert struct.unpack_from('<I',data,36)[0]&0x400 # EABI hard float
  elif n.endswith('.py'):compile(data,n,'exec')
  perms[n]=0o755 if n==AIS_PATH else 0o644;changes[n]=data
 output=[];inode=max(r[2][0] for r in rows)
 for name,raw,nums,data,exact in rows:
  if name=='TRAILER!!!':
   for addition in sorted(changes.keys()-oldby.keys()):
    assert str(Path(addition).parent) in oldby
    inode+=1;vals=[inode,stat.S_IFREG|perms[addition],0,0,1,0,0,0,0,0,0,0,0]
    output.append(record(('./'+addition).encode()+b'\x00',vals,changes[addition]))
  if name in changes:
   assert stat.S_ISREG(nums[1]) and nums[2:4]==[0,0] and nums[4]==1 and stat.S_IMODE(nums[1])==perms[name],name
   exact=record(raw,nums,changes[name])
  output.append(exact)
 raw=b''.join(output);raw+=b'\0'*(-len(raw)%512);newby={r[0]:r for r in raw_rows(raw)}
 assert set(newby)==set(oldby)|set(changes)
 assert {n for n in oldby if oldby[n][-1]!=newby[n][-1]}==set(changes)&set(oldby)
 assert all(newby[n][3]==v for n,v in changes.items())
 assert sha(newby[DMA_PATH][3])==DMA_SHA
 for n in (AIS_PATH,'opt/pmw/pmw/libpmw_dma_page_reader.so'):
  assert newby[n][-1]==oldby[n][-1]
 rebuilt=replace_ramdisk(fit,gzip.compress(raw,compresslevel=9,mtime=0));newparts=fdt_images(rebuilt)
 assert set(newparts)==set(parts) and [n for n in parts if parts[n]!=newparts[n]]==['ramdisk@1']
 suffix=old[-16:-4];dfu=rebuilt+suffix+struct.pack('<I',zlib.crc32(rebuilt+suffix)^0xffffffff);assert verify_dfu(dfu)==rebuilt
 loader=inputs['pluto_ram_loader.py'].decode()
 for k,v in {'NAME':repr(IMAGE),'SIZE':str(len(dfu)),'SHA':repr(sha(dfu))}.items():
  loader,count=re.subn(rf'(?m)^{k} = .+$',f'{k} = {v}',loader);assert count==1
 compile(loader,'pluto_ram_loader.py','exec')
 ev=json.loads(a.evidence.read_text());runtime=oldmanifest['runtime_files']|{n:sha(v) for n,v in changes.items()}
 revised=oldmanifest|dict(scope='Area06/30 consolidated navigation + time + stability + AIS, RAM-only bench; offline validation',runtime_revision='overlay manifest SHA256 '+sha(a.manifest.read_bytes()),prior_runtime_revision=oldmanifest['runtime_revision'],original_dfu_sha256=OLD_DFU_SHA,dfu_sha256=sha(dfu),dfu_bytes=len(dfu),fit_bytes=len(rebuilt),payload=payload_manifest(newparts),rootfs_verification=dict(original_entries=len(oldby),new_entries=len(newby),unchanged_raw_entries=sum(oldby[n][-1]==newby[n][-1] for n in oldby),exact_changed_paths=sorted(changes)),runtime_files=runtime,prior_verified_tests=oldmanifest['verified_tests'],verified_tests=ev,signoff='Offline gates only; RAM loading; no flash. Real RF captures were decoded offline; field runtime performance/recovery unqualified')
 files=inputs|{IMAGE:dfu,'pluto_ram_loader.py':loader.encode(),'BUILD_MANIFEST.json':(json.dumps(revised,indent=2,ensure_ascii=False)+'\n').encode(),'README_RU.md':a.readme.read_bytes()}
 # Other scripts still must not reference the removed filename.
 for n,d in files.items():
  if n.endswith(('.cmd','.py','.md')):assert b'pmw_area06_30_ais_ram.dfu' not in d,n
 a.out.mkdir(parents=True,exist_ok=True);folder=a.out/NAME;folder.mkdir();archive=a.out/(NAME+'.zip')
 with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
  for n,data in sorted(files.items()):
   dst=folder/safe(n);dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(data);info=zipfile.ZipInfo(n,date_time=(2026,1,1,0,0,0));info.external_attr=(stat.S_IFREG|0o644)<<16;z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED)
 with zipfile.ZipFile(archive) as z:
  assert z.testzip() is None and set(z.namelist())==set(files) and all(z.read(n)==data for n,data in files.items())
  assert not any(n.startswith(NAME+'/') for n in z.namelist())
 print(json.dumps(dict(zip=str(archive),zip_bytes=archive.stat().st_size,zip_sha256=sha(archive.read_bytes()),dfu_sha256=sha(dfu),dfu_bytes=len(dfu),rootfs=revised['rootfs_verification']),indent=2))
if __name__=='__main__':main()
