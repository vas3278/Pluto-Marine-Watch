"""Offline guarded SF DFU tests: simulated device, no USB commands."""
import hashlib,json,struct,sys,tempfile,unittest,zlib
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'firmware/windows_ram_loader'))
import pluto_flash_tool as f
from pluto_ram_loader import Refused,ram_device

def make_fit(label=b'a'):
    strings=bytearray();structs=bytearray();offsets={}
    def token(t):structs.extend(struct.pack('>I',t))
    def align():structs.extend(b'\0'*(-len(structs)%4))
    def start(n):token(1);structs.extend(n.encode()+b'\0');align()
    def end():token(2)
    def prop(n,b):
        if n not in offsets:offsets[n]=len(strings);strings.extend(n.encode()+b'\0')
        token(3);structs.extend(struct.pack('>II',len(b),offsets[n])+b);align()
    start('');prop('magic',f.MAGIC+b'\0');start('images')
    for name in ('fpga@1','linux_kernel@1','ramdisk@1','fdt@1'):
        start(name)
        if name.startswith('fdt'):
            data=struct.pack('>2I',0xd00dfeed,40)+bytes(32);prop('type',b'flat_dt\0');prop('data',data)
        else:
            data=name.encode()+label;prop('data',data);start('hash@1');prop('algo',b'md5\0');prop('value',hashlib.md5(data).digest());end()
        end()
    end();end();token(9);off=56;ss=off+len(structs);total=ss+len(strings)
    return struct.pack('>10I',0xd00dfeed,total,off,ss,40,17,16,0,len(strings),len(structs))+bytes(16)+structs+strings

def env(size,ok=True):
    data=(b'dfu_sf=run dfu_sf_info && dfu 0 sf 0:0:40000000:0 && if test ${dfu_alt_num} = 1; then set fit_size ${filesize} && env save; fi\0\0' if ok else b'dfu_sf=unknown\0\0').ljust(size-4,b'\0')
    return struct.pack('<I',zlib.crc32(data))+data

def listing(parts,dev=7):
    return '\n'.join(f'Found DFU: [0456:b674] ver=0221, devnum={dev}, cfg=1, intf=0, path="1-1", alt={k}, name="{v[0]}", serial="UNKNOWN"' for k,v in parts.items())

class Fake:
    def __init__(self):
        self.parts={alt:bytes(size) for alt,(_,size) in f.PARTS.items()};self.parts[1]=make_fit().ljust(f.LIMIT,b'\xff');self.parts[3]=env(f.PARTS[3][1]);self.writes=[];self.exits=0;self.block=False;self.bad_readback=False;self.fail_download=False;self.second_bad=False;self.reads=0;self.lst=listing(f.PARTS)
    def verify_options(self):pass
    def require_no_stock_pluto(self):
        if self.block:raise Refused('second Pluto')
    def dfu(self,*args,timeout=10):
        if args==('-l',):return self.lst
        alt=next(k for k,v in f.PARTS.items() if v[0]==args[args.index('-a')+1]);assert args[args.index('-n')+1]=='7'
        if '-U' in args:
            raw=self.parts[alt]
            if alt==1:
                self.reads+=1
                if self.second_bad and self.reads==2:raw=raw[:-1]+b'\x11'
                if self.bad_readback and self.writes:raw=b'\0'+raw[1:]
            Path(args[args.index('-U')+1]).write_bytes(raw);return 'Upload done.'
        if '-D' in args:
            self.writes.append(alt);assert alt==1
            if self.fail_download:raise Refused('transfer failure')
            value=f.check_dfu(Path(args[args.index('-D')+1]).read_bytes());self.parts[1]=value.ljust(f.LIMIT,b'\xff');return 'Download done.'
        if '-e' in args:self.exits+=1;return 'Done'
        raise AssertionError(args)

class Tests(unittest.TestCase):
    def setUp(self):
        self.parts={0:('boot.dfu',0x2000),1:('firmware.dfu',0x4000),2:('uboot-extra-env.dfu',0x1000),3:('uboot-env.dfu',0x1000),4:('spare.dfu',0x1000)}
        self.addCleanup(patch.stopall);patch.object(f,'PARTS',self.parts).start();patch.object(f,'LIMIT',0x4000).start();self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'backup';self.b=Fake();self.new=f.make_dfu(make_fit(b'b'))
    def back(self):return f.backup(self.b,self.path)
    def test_strict_sf_only(self):
        self.assertEqual(f.flash_device(self.b.lst).devnum,7)
        with self.assertRaises(Refused):ram_device(self.b.lst)
        for bad in (listing({0:('dummy.dfu',0),1:('firmware.dfu',0)}),self.b.lst+'\n'+self.b.lst, self.b.lst.replace('alt=2','alt=5'),self.b.lst.replace('devnum=7','devnum=8',1),''):
            with self.assertRaises(Refused):f.flash_device(bad)
    def test_roundtrip_backup(self):
        m=self.back();self.assertTrue(m['fit_size_supported']);self.assertTrue(m['double_read_verified']);self.assertFalse(self.b.writes);self.assertEqual(self.b.reads,2)
        self.assertEqual(f.read_backup(self.path)[1],make_fit());self.assertEqual((self.path/'original_pluto.frm').read_bytes()[-33:],hashlib.md5(make_fit()).hexdigest().encode()+b'\n')
    def test_change_only_firmware_then_restore(self):
        self.back();f.write_verified(self.b,self.path,self.new);self.assertEqual(self.b.writes,[1]);self.assertEqual(self.b.exits,1)
        f.write_verified(self.b,self.path,(self.path/'original_firmware.dfu').read_bytes(),restore=True);self.assertEqual(self.b.writes,[1,1]);self.assertEqual(self.b.exits,2)
        self.assertEqual(f.valid_fit(self.b.parts[1]),make_fit())
    def test_fail_without_backup(self):
        with self.assertRaises(OSError):f.write_verified(self.b,self.path,self.new)
        self.assertFalse(self.b.writes)
    def test_bad_second_read(self):
        self.b.second_bad=True
        with self.assertRaises(Refused):self.back()
        self.assertFalse((self.path/'BACKUP_MANIFEST.json').exists());self.assertFalse(self.b.writes)
    def test_corrupted_backup(self):
        self.back();(self.path/'boot.dfu.raw').write_bytes(b'bad')
        with self.assertRaises(Refused):f.write_verified(self.b,self.path,self.new)
        self.assertFalse(self.b.writes)
    def test_unsupported_env_refuses_write(self):
        self.b.parts[3]=env(self.parts[3][1],False);self.assertFalse(self.back()['fit_size_supported'])
        with self.assertRaises(Refused):f.write_verified(self.b,self.path,self.new)
        self.assertFalse(self.b.writes)
    def test_device_changed_and_second_device(self):
        self.back();self.b.block=True
        with self.assertRaises(Refused):f.write_verified(self.b,self.path,self.new)
        self.b.block=False;self.b.parts[0]=b'\x12'+self.b.parts[0][1:]
        with self.assertRaises(Refused):f.write_verified(self.b,self.path,self.new)
        self.assertFalse(self.b.writes)
    def test_readback_mismatch_never_exits(self):
        self.back();self.b.bad_readback=True
        with self.assertRaises(Refused):f.write_verified(self.b,self.path,self.new)
        self.assertEqual(self.b.writes,[1]);self.assertEqual(self.b.exits,0)
    def test_download_failure_never_exits_or_retries(self):
        self.back();self.b.fail_download=True
        with self.assertRaises(Refused):f.write_verified(self.b,self.path,self.new)
        self.assertEqual(self.b.writes,[1]);self.assertEqual(self.b.exits,0)
    def test_fit_and_dfu_corruption(self):
        self.assertEqual(f.check_dfu(self.new),make_fit(b'b'))
        with self.assertRaises(Refused):f.check_dfu(self.new[:-1]+b'\x00')
        with self.assertRaises(Refused):f.valid_fit(make_fit(b'b').replace(b'fpga@1b',b'fpga@1c',1))
    def test_current_firmware_changed_requires_new_backup(self):
        self.back();self.b.parts[1]=make_fit(b'c').ljust(f.LIMIT,b'\xff')
        with self.assertRaises(Refused):f.write_verified(self.b,self.path,self.new)
        self.assertFalse(self.b.writes)
    def test_recovery_requires_original(self):
        self.back()
        with self.assertRaises(Refused):f.write_verified(self.b,self.path,self.new,restore=True)
        self.assertFalse(self.b.writes)
    def test_sf_size_gate_blocks_download_and_restore(self):
        self.back()
        for image,restore in ((self.new,False),((self.path/'original_firmware.dfu').read_bytes(),True)):
            with patch.object(f,'SF_SAFE_LIMIT',len(f.check_dfu(image))-1),self.assertRaises(Refused):
                f.write_verified(self.b,self.path,image,restore=restore)
        self.assertEqual(self.b.writes,[]);self.assertEqual(self.b.exits,0)
    def test_frm_export_matches_stock_trailer_and_requires_backup(self):
        out=Path(self.tmp.name)/'pluto.frm';self.back();fit=f.check_dfu(self.new)
        self.assertEqual(f.prepare_frm(self.path,self.new,out),f.sha(fit))
        self.assertEqual(out.read_bytes(),fit+hashlib.md5(fit).hexdigest().encode()+b'\n')
        with self.assertRaises(FileExistsError):f.prepare_frm(self.path,self.new,out)
        out.unlink()
        with patch.object(f,'SF_SAFE_LIMIT',len(make_fit())-1),self.assertRaises(Refused):f.prepare_frm(self.path,self.new,out)
        self.assertFalse(out.exists())
    def test_frm_readback_checks_env_and_identity_read_only(self):
        self.back();fit=f.check_dfu(self.new);self.b.parts[1]=fit.ljust(f.LIMIT,b'\xff')
        original=f.env_values(self.b.parts[3]);envdict=original|{'fit_size':format(len(fit),'X')}
        def put_env(values):
            raw=('\0'.join(k+'='+v for k,v in values.items())+'\0\0').encode().ljust(self.parts[3][1]-4,b'\0')
            self.b.parts[3]=struct.pack('<I',zlib.crc32(raw))+raw
        put_env(envdict)
        self.assertEqual(f.verify_programmed(self.b,self.path,self.new),f.sha(fit))
        for values in (envdict|{'fit_size':'1'},envdict|{'hostname':'unexpected'},original):
            put_env(values)
            with self.assertRaises(Refused):f.verify_programmed(self.b,self.path,self.new)
        put_env(envdict);self.b.parts[4]=b'X'+self.b.parts[4][1:]
        with self.assertRaises(Refused):f.verify_programmed(self.b,self.path,self.new)
        self.assertFalse(self.b.writes);self.assertEqual(self.b.exits,0)
    def test_candidate_exact_qualified_manifest(self):
        root=Path(self.tmp.name);name='pmw_area06_30_live_scheduler_ram.dfu';fit=f.check_dfu(self.new);commit='a'*40
        (root/name).write_bytes(self.new)
        manifest=dict(schema=3,method='stock_frm_only',image=name,partition='firmware.dfu',source_commit=commit,bytes=len(self.new),sha256=f.sha(self.new),fit_bytes=len(fit),fit_sha256=f.sha(fit),physical_qualification=True,qualification=dict(operator_approved=True,physical_ram_checked=True,runtime_revision=commit,dfu_sha256=f.sha(self.new)))
        build=dict(runtime_revision=commit,dfu_sha256=f.sha(self.new),dfu_bytes=len(self.new));(root/'BUILD_MANIFEST.json').write_text(json.dumps(build))
        def save(data):(root/'FLASH_MANIFEST.json').write_text(json.dumps(data))
        save(manifest);self.assertEqual(f.candidate(root),self.new)
        for change in (dict(schema=1),dict(schema=2),dict(method='sf_dfu'),dict(physical_qualification=False),dict(partition='boot.dfu'),dict(fit_sha256='0'*64),dict(image='../flash.dfu'),dict(qualification={}),dict(qualification=manifest['qualification']|dict(dfu_sha256='0'*64)),dict(qualification=manifest['qualification']|dict(operator_approved=False))):
            save(manifest|change)
            with self.assertRaises(Refused):f.candidate(root)
        save(manifest);(root/'BUILD_MANIFEST.json').write_text(json.dumps(build|dict(runtime_revision='b'*40)))
        with self.assertRaises(Refused):f.candidate(root)
        self.assertFalse(self.b.writes)
    def test_ram_package_cannot_apply_new_flash(self):
        with self.assertRaises(Refused):f.candidate(Path(self.tmp.name))

if __name__=='__main__':unittest.main()
