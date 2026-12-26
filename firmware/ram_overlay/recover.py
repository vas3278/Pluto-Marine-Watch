"""Offline recovery from exact delivered artifacts. Data only; never execute installer."""
import ast,base64,gzip,hashlib,json,stat,struct,zipfile,zlib
from pathlib import Path,PurePosixPath

BASE_SHA="0c51302fe6988b53e06b7a517a89a2f617f9dcb52649d2d309786092b6576bd5"
UPDATE_SHA="a8a2eec6fbbc52ea2668b3c97aea0b94a0dce515f42c4aba8c5405f3044f4b5d"
DFU_NAME="pmw_area06_30_sql_autostart_ram.dfu"
def sha(b):return hashlib.sha256(b).hexdigest()
def safe(name):
    p=PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or not p.parts:raise ValueError(name)
    return p.as_posix()
def write(root,name,data,mode=None):
    p=root/safe(name);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    if mode is not None:p.chmod(mode&0o777)
def fdt_images(blob):
    h=struct.unpack_from(">10I",blob)
    magic,total,off,strings,_,ver,_,_,strings_len,struct_len=h
    assert magic==0xd00dfeed and total==len(blob) and ver>=16
    assert off+struct_len<=total and strings+strings_len<=total
    names=blob[strings:strings+strings_len];stop=off+struct_len;path=[];props={}
    def pad(n):return (n+3)&~3
    while off<stop:
        token=struct.unpack_from(">I",blob,off)[0];off+=4
        if token==1:
            end=blob.index(b"\0",off,stop);name=blob[off:end].decode();off=pad(end+1);path.append(name)
        elif token==2:path.pop()
        elif token==3:
            n,no=struct.unpack_from(">II",blob,off);off+=8
            name=names[no:names.index(b"\0",no)].decode()
            assert off+n<=stop
            props[tuple(path)+(name,)]=blob[off:off+n];off=pad(off+n)
        elif token==4:continue
        elif token==9:break
        else:raise ValueError(token)
    assert not path
    images={k[2]:v for k,v in props.items() if len(k)==4 and k[:2]==("","images") and k[3]=="data"}
    for name,value in images.items():
        for key,digest in props.items():
            if len(key)==5 and key[:3]==("","images",name) and key[4]=="value":
                algo=props.get(key[:-1]+("algo",),b"").rstrip(b"\0").decode()
                if algo in ("sha256","sha1","md5"):assert hashlib.new(algo,value).digest()==digest
                elif algo=="crc32":assert struct.pack(">I",zlib.crc32(value))==digest
    return images
def newc(blob):
    offset=0;rows={}
    while offset<len(blob):
        start=offset
        assert blob[offset:offset+6]==b"070701"
        nums=[int(blob[i:i+8],16) for i in range(offset+6,offset+110,8)]
        offset+=110
        raw=blob[offset:offset+nums[11]];assert raw[-1:]==b"\0"
        name=raw[:-1].decode();offset=(offset+nums[11]+3)&~3
        data=blob[offset:offset+nums[6]];offset=(offset+nums[6]+3)&~3
        if name=="TRAILER!!!":break
        n=name.removeprefix("./")
        if n==".":continue
        assert n not in rows
        rows[n]=(nums,data)
    assert not blob[offset:].strip(b"\0")
    return rows

def recover(base_zip,update_zip,out):
    assert sha(base_zip.read_bytes())==BASE_SHA and sha(update_zip.read_bytes())==UPDATE_SHA
    with zipfile.ZipFile(base_zip) as z,zipfile.ZipFile(update_zip) as u:
        assert z.testzip() is None and u.testzip() is None
        base=json.loads(z.read("BUILD_MANIFEST.json"));update=json.loads(u.read("BUILD_MANIFEST.json"))
        dfu=z.read(DFU_NAME)
        assert sha(dfu)==base["dfu_sha256"]==update["base_dfu_sha256"] and len(dfu)==base["dfu_bytes"]
        assert dfu[-16:-4]==struct.pack("<HHHH3sB",0xffff,0xb673,0x0456,0x0100,b"UFD",16)
        assert struct.unpack("<I",dfu[-4:])[0]==zlib.crc32(dfu[:-4])^0xffffffff
        images=fdt_images(dfu[:-16])
        assert {k:dict(bytes=len(v),sha256=sha(v)) for k,v in images.items()}==base["payload"]
        for name,data in images.items():write(out/"fit-components",name,data)
        rows=newc(gzip.decompress(images["ramdisk@1"]))
        for name,expected in base["runtime_files"].items():assert sha(rows[name][1])==expected
        selected={}
        for name,(nums,data) in rows.items():
            if name.startswith("opt/pmw/") or name.startswith("usr/bin/pmw-") or name.startswith("usr/libexec/pmw-") or name in (
                "etc/init.d/rcS","etc/init.d/rcK","etc/init.d/S22pmw_rf_safe","etc/init.d/S23udc","etc/init.d/S40network","etc/init.d/S41network","etc/init.d/S99pmw-bench","etc/fstab"):
                mode=nums[1]
                if stat.S_ISREG(mode):
                    assert nums[4]==1 and nums[2:4]==[0,0],name
                    selected[name]=(data,mode)
                elif stat.S_ISLNK(mode):
                    raise ValueError(f"Relevant symlink needs explicit representation: {name}")
        for name,(data,mode) in selected.items():write(out/"runtime-base-26cc8c0",name,data,mode)
        installer=u.read("pmw_ais_capture_update.py");assert sha(installer)==update["installer_sha256"]
        # Parse literals, not import, eval or execute program.
        syntax=ast.parse(installer.decode())
        def literal(name):
            stmt=next(s for s in syntax.body if isinstance(s,ast.Assign) and len(s.targets)==1 and isinstance(s.targets[0],ast.Name) and s.targets[0].id==name)
            return ast.literal_eval(stmt.value)
        entries=literal("ENTRIES");controllers=literal("CONTROLLERS")
        assert set(update["files"])=={r[0] for r in entries}
        for name,expected in controllers.items():assert sha(selected[name.lstrip("/")][0])==expected
        current=dict(selected)
        for name,old,new,mode in entries:
            previous=base64.b64decode(old,validate=True) if old is not None else None
            value=base64.b64decode(new,validate=True)
            meta=update["files"][name]
            assert meta["base_sha256"]==(sha(previous) if previous is not None else None) and sha(value)==meta["update_sha256"] and int(meta["mode"],8)==mode
            if previous is None:assert name not in selected
            else:assert selected[name][0]==previous and stat.S_IMODE(selected[name][1])==mode
            current[name]=(value,stat.S_IFREG|mode)
        for name,(data,mode) in current.items():write(out/"runtime-capture-960e712",name,data,mode)
        for name in z.namelist():
            if name!=DFU_NAME:write(out/"windows-loader-inputs",name,z.read(name))
        for name in u.namelist():write(out/"windows-capture-updater",name,u.read(name))
        write(out,"source-artifact-hashes.json",json.dumps({
            "base":BASE_SHA,"update":UPDATE_SHA,"dfu":sha(dfu),"base_revision":base["runtime_revision"],"capture_revision":update["source_revision"],
            "base_runtime":{n:{"sha256":sha(v[0]),"mode":oct(stat.S_IMODE(v[1]))} for n,v in selected.items()},
            "capture_runtime":{n:{"sha256":sha(v[0]),"mode":oct(stat.S_IMODE(v[1]))} for n,v in current.items()},
            "recovered_fit_payloads":base["payload"]},indent=2).encode())
        print("PASS:",len(images),"FIT payloads;",len(rows),"CPIO entries;",len(selected),"base runtime files;",len(current),"capture runtime files;",len(entries),"exact updater deltas")
if __name__=="__main__":
    import sys
    recover(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]))
