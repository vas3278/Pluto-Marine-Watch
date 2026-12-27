"""One or two configured digital IQ routes in dedicated volatile storage."""
import ctypes as C
import errno
import json
import os
from pathlib import Path
import stat
import subprocess
import time

ROOT=Path("/run/pmw-iq")
FILES=("IQ1.iq24","IQ2.iq24")
STATUS="capture.json"
FREQ=(161975000,162025000)
RATE=50000
RESERVE=128*1024*1024
ACTIVE=("preparing","recording")
TERMINAL=("complete","error")
EXTRA=4*1024*1024

def mem_available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):return int(line.split()[1])*1024
    raise OSError("MemAvailable unavailable")

def private_dir(root):
    st=root.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077:
        raise OSError("unsafe capture directory")

def mount_is_ours(root):
    matches=[]
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left,right=line.split(" - ",1)
        if left.split()[4]==str(root):matches.append(right.split()[:2])
    if not matches:return False
    if matches!=[["tmpfs","pmw-iq"]]:raise OSError("unexpected capture mount")
    return True

def read_status(root=ROOT):
    try:
        private_dir(root)
        if root==ROOT and not mount_is_ours(root):
            if (root/STATUS).exists():raise OSError("capture metadata outside dedicated tmpfs")
            return None
        fd=os.open(root/STATUS,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,"rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):raise OSError("invalid metadata")
            raw=f.read(16385)
        if len(raw)>16384:raise OSError("oversize capture metadata")
        info=json.loads(raw)
        if not isinstance(info,dict) or info.get("state") not in (*ACTIVE,*TERMINAL):raise ValueError("invalid capture metadata")
        target=info.get("expected_samples")
        rows=info.get("channels")
        if (type(target) is not int or not 1<=target<=RATE*300 or info.get("expected_bytes_per_file")!=target*6 or
                not isinstance(rows,list) or not 1<=len(rows)<=2):raise ValueError("invalid capture metadata dimensions")
        if root==ROOT and (type(info.get("seconds")) is not int or not 10<=info["seconds"]<=300 or target!=info["seconds"]*RATE):
            raise ValueError("invalid production capture duration")
        ids=set();freqs=set()
        for r,name in zip(rows,FILES):
            if (not isinstance(r,dict) or r.get("file")!=name or type(r.get("frequency_hz")) is not int or
                    not 0<r["frequency_hz"] or type(r.get("route_id")) is not int or not 0<=r["route_id"]<128 or
                    r["route_id"] in ids or r["frequency_hz"] in freqs or
                    type(r.get("samples")) is not int or not 0<=r["samples"]<=target or r.get("bytes")!=r["samples"]*6):
                raise ValueError("invalid capture channel metadata")
            ids.add(r["route_id"]);freqs.add(r["frequency_hz"])
        return info
    except FileNotFoundError:return None

def write_status(info,root=ROOT):
    private_dir(root)
    if root==ROOT and not mount_is_ours(root):raise OSError("capture tmpfs not verified")
    temp=root/".capture.new"
    # Exclusive name within privately owned dedicated directory, atomic replace.
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,"w") as f:
            st=os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1:raise OSError("unsafe metadata staging file")
            f.truncate(0)
            json.dump(info,f,separators=(",",":"))
        os.replace(temp,root/STATUS)
    finally:
        try:temp.unlink()
        except FileNotFoundError:pass

def make_metadata(seconds,routes,plan_id):
    if type(seconds) is not int or not 10<=seconds<=300:raise ValueError("capture duration must be 10–300 seconds")
    if not isinstance(routes,list) or not 1<=len(routes)<=2 or not isinstance(plan_id,str) or not plan_id:
        raise ValueError("one or two configured digital routes required")
    if (any(type(r.get("route_id")) is not int or not 0<=r["route_id"]<128 or
            type(r.get("frequency_hz")) is not int or r["frequency_hz"]<=0 for r in routes) or
            len({r["route_id"] for r in routes})!=len(routes) or len({r["frequency_hz"] for r in routes})!=len(routes)):
        raise ValueError("invalid or duplicate capture route")
    return dict(state="preparing",seconds=seconds,sample_rate_hz=RATE,format="signed IQ24 little-endian interleaved I,Q",
                bytes_per_sample=6,expected_samples=seconds*RATE,expected_bytes_per_file=seconds*RATE*6,
                first_frame_index_unit="ADC input samples from receiver epoch; IQ ordinal × FFT hop",
                plan_id=plan_id,channels=[dict(frequency_hz=r["frequency_hz"],file=n,route_id=r["route_id"],
                label=str(r.get("label",""))[:80],mode=str(r.get("mode",""))[:24],
                first_sample=None,first_frame_index=None,samples=0,bytes=0) for r,n in zip(routes,FILES)],
                created_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),error=None,gap=None)

def prepare(seconds,routes,plan_id,root=ROOT):
    info=make_metadata(seconds,routes,plan_id);size=len(info["channels"])*info["expected_bytes_per_file"]+EXTRA
    if mem_available()<size+RESERVE:raise OSError("insufficient RAM for capture + 128 MiB reserve")
    root.mkdir(mode=0o700,exist_ok=True);private_dir(root)
    if not mount_is_ours(root):
        if any(root.iterdir()):raise OSError("capture directory is not empty")
        subprocess.run(["/bin/mount","-t","tmpfs","-o",f"size={size},mode=0700,nosuid,nodev,noexec","pmw-iq",str(root)],
                       check=True,timeout=5)
        if not mount_is_ours(root):raise OSError("capture tmpfs not verified")
    if any(root.iterdir()):raise OSError("previous capture remains; download and clear explicitly")
    # Existing empty capture mount may have been sized for the shorter option.
    v=os.statvfs(root)
    if v.f_bavail*v.f_frsize<size-EXTRA:
        # Only our verified, empty mount can be replaced; never an existing capture.
        subprocess.run(["/bin/umount",str(root)],check=True,timeout=5)
        subprocess.run(["/bin/mount","-t","tmpfs","-o",f"size={size},mode=0700,nosuid,nodev,noexec","pmw-iq",str(root)],check=True,timeout=5)
        if not mount_is_ours(root):raise OSError("capture tmpfs not verified")
    made=[]
    try:
        for row in info["channels"]:
            name=row["file"]
            fd=os.open(root/name,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);made.append(name)
            try:os.posix_fallocate(fd,0,info["expected_bytes_per_file"])
            finally:os.close(fd)
        if mem_available()<RESERVE:raise OSError("RAM reserve below 128 MiB after allocation")
        write_status(info,root)
        return info
    except BaseException:
        for name in made:(root/name).unlink(missing_ok=True)
        raise

def open_fixed(root,name,flags):
    if name not in (*FILES,STATUS):raise ValueError("unknown capture file")
    private_dir(root)
    if root==ROOT and not mount_is_ours(root):raise OSError("capture tmpfs not verified")
    fd=os.open(root/name,flags|os.O_NOFOLLOW)
    st=os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1:
        os.close(fd);raise OSError("unsafe capture file")
    return fd

def terminalize(info,root=ROOT):
    # Only checked prefix is downloadable; preallocation is never evidence.
    for row in info["channels"]:
        fd=open_fixed(root,row["file"],os.O_RDWR)
        try:os.ftruncate(fd,row["bytes"])
        finally:os.close(fd)
    write_status(info,root)

def fail_pending(message,root=ROOT):
    info=read_status(root)
    if info and info["state"] in ACTIVE:
        info.update(state="error",error=str(message)[:512],gap="capture interrupted; committed prefix only")
        terminalize(info,root)

def clear(root=ROOT):
    if not mount_is_ours(root):raise OSError("capture tmpfs not verified")
    info=read_status(root)
    if not info or info["state"] not in TERMINAL:raise ValueError("capture is not finished")
    names=tuple(r["file"] for r in info["channels"])+(STATUS,)
    if {p.name for p in root.iterdir()}!=set(names):raise OSError("unexpected capture files; refusing deletion")
    for name in names:
        fd=open_fixed(root,name,os.O_RDONLY);os.close(fd)
    for name in names:(root/name).unlink()
    subprocess.run(["/bin/umount",str(root)],check=True,timeout=5)

class CaptureTap:
    def __init__(self,seconds,root=ROOT):
        self.seconds=seconds;self.root=root;self.fds=[];self.info=None
        self.enabled=False;self.last=0;self.terminal=False
    def attach(self,lib,handle,config):
        try:
            self.info=read_status(self.root)
            if not self.info or self.info["state"]!="preparing" or self.info["seconds"]!=self.seconds:
                raise ValueError("capture not prepared")
            if config["sample_rate_hz"]!=RATE*config["hop"]:raise ValueError("unexpected digital sample rate")
            if self.info["plan_id"]!=config["plan_id"]:raise ValueError("capture plan changed")
            routes=[]
            for row in self.info["channels"]:
                route=row["route_id"]
                if not 0<=route<len(config["routes"]):raise ValueError("capture route out of range")
                r=config["routes"][route]
                if r["kind"]!="digital" or r["frequency_hz"]!=row["frequency_hz"]:
                    raise ValueError("capture route is not configured digital IQ")
                routes.append(route)
            self.lib=lib;self.handle=handle
            lib.pmw_native_capture_abi.argtypes=();lib.pmw_native_capture_abi.restype=C.c_uint
            if lib.pmw_native_capture_abi()!=2:raise ValueError("capture ABI mismatch")
            lib.pmw_native_capture_new.argtypes=(C.c_void_p,C.c_uint,C.c_int,C.c_uint,C.c_int,C.c_uint64)
            lib.pmw_native_capture_new.restype=C.c_int
            lib.pmw_native_capture_status.argtypes=(C.c_void_p,C.POINTER(C.c_uint64),C.c_uint,C.c_uint)
            lib.pmw_native_capture_status.restype=C.c_int
            for row in self.info["channels"]:self.fds.append(open_fixed(self.root,row["file"],os.O_RDWR))
            second=routes[1] if len(routes)==2 else 0xffffffff
            fd2=self.fds[1] if len(routes)==2 else -1
            rc=lib.pmw_native_capture_new(handle,routes[0],self.fds[0],second,fd2,self.info["expected_samples"])
            if rc:raise OSError(rc,os.strerror(rc))
            self.enabled=True
            self.info.update(state="recording",plan_id=config["plan_id"],input_sample_rate_hz=config["sample_rate_hz"],
                             fft_hop=config["hop"],started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()))
            write_status(self.info,self.root)
        except (OSError,ValueError,AttributeError,KeyError,TypeError) as e:
            self.abort(e)
    def abort(self,error):
        if self.enabled:
            try:self._update(True)
            except Exception:pass
        self._close()
        try:fail_pending(error,self.root)
        except Exception:pass
    def _close(self):
        for fd in self.fds:
            try:os.close(fd)
            except OSError:pass
        self.fds=[];self.enabled=False;self.terminal=True
    def _update(self,finish,operator_reason=None):
        out=(C.c_uint64*6)()
        rc=self.lib.pmw_native_capture_status(self.handle,out,6,int(finish))
        if rc:raise OSError(rc,os.strerror(rc))
        state,err,a,n,b,m=out
        if state==3 and not finish:
            # Native fault may leave a buffered valid prefix on the other route.
            rc=self.lib.pmw_native_capture_status(self.handle,out,6,1)
            if rc:raise OSError(rc,os.strerror(rc))
            state,err,a,n,b,m=out
        for row,first,count in zip(self.info["channels"],(a,b),(n,m)):
            row.update(first_sample=int(first) if count else None,
                       first_frame_index=int(first)*self.info["fft_hop"] if count else None,samples=int(count),bytes=int(count)*6)
        if state==2 and all(r["samples"]==self.info["expected_samples"] for r in self.info["channels"]):
            self.info.update(state="complete",error=None,gap=False)
        elif state in (2,3) or finish:
            self.info.update(state="error",error=operator_reason or f"native capture errno {err or errno.EIO}",gap="operator-disabled capture; retained prefix" if operator_reason else "incomplete/discontinuous capture")
        if self.info["state"] in TERMINAL:
            self.info["finished_utc"]=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())
            terminalize(self.info,self.root);self._close()
        else:write_status(self.info,self.root)
    def stop_route(self,ch):
        if self.enabled and any(r["route_id"]==ch for r in self.info["channels"]):
            self._update(True,"operator_disabled_route")
            if self.enabled:raise ValueError("native capture did not terminate")

    def tick(self,finish=False):
        if not self.enabled:return
        now=time.monotonic()
        if not finish and now-self.last<.75:return
        self.last=now
        try:self._update(finish)
        except Exception as e:self.abort(e)
