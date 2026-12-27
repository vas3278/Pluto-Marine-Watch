"""Private RAM-only named plans and exact launch descriptors.
No flash writes; the active file is only promoted after a verified restart.
"""
import json
import os
from pathlib import Path
import stat
import tempfile
import sys
import threading
from .plan_builder import build, factory_request
from .plan_preview import prepare, MAX_PREVIEW_BYTES

ROOT=Path("/run/pmw-bench")
ACTIVE="plan-active.json"
PENDING="plan-pending.json"
LIBRARY="plan-library.json"
MAX_NAMED=16
MAX_LIBRARY=MAX_PREVIEW_BYTES*MAX_NAMED
# Bound activation to the known sustained factory transport envelope.
FACTORY=build(factory_request(standard_capacity=30),allow_extended_tuning=True,standard_capacity=30)
MAX_DMA=FACTORY["metrics"]["dma_bytes_s_ceiling"]

def validate(request):
    if not isinstance(request,dict):raise ValueError("invalid plan")
    info=prepare(request,standard_capacity=30)
    canonical=dict(info["draft_request"],allow_extended_tuning=request.get("allow_extended_tuning",False))
    config=info["preview"]
    # RF validation on an actual device remains a separate test.
    if config["metrics"]["dma_bytes_s_ceiling"]>MAX_DMA:
        reason="DMA estimate exceeds the tested Marine envelope"
    else:reason=None
    return dict(info,request=canonical,activation_allowed=reason is None,activation_blocker=reason)

def require_activatable(request):
    value=validate(request)
    if not value["activation_allowed"]:raise ValueError(value["activation_blocker"])
    return value

def plan_name(name):
    if not isinstance(name,str) or not name.strip() or len(name)>64 or any(ord(c)<32 for c in name):
        raise ValueError("invalid saved plan name")
    return name.strip()

class PlanStore:
    def __init__(self,root=ROOT):
        self.root=Path(root)
        self.lock=threading.RLock()
    def _root(self):
        self.root.mkdir(mode=0o700,parents=False,exist_ok=True)
        s=self.root.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077:
            raise OSError("unsafe RAM plan directory")
    def _read(self,name,limit):
        self._root()
        try:fd=os.open(self.root/name,os.O_RDONLY|os.O_NOFOLLOW)
        except FileNotFoundError:return None
        try:
            s=os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077 or s.st_nlink!=1 or s.st_size>limit:
                raise OSError("unsafe plan file")
            with os.fdopen(fd,"rb") as f:
                fd=None
                data=f.read(limit+1)
            if len(data)>limit:raise ValueError("plan file too large")
            return json.loads(data)
        finally:
            if fd is not None:os.close(fd)
    def _write(self,name,value,limit):
        self._root()
        data=json.dumps(value,ensure_ascii=False,separators=(",",":")).encode()
        if len(data)>limit:raise ValueError("plan file too large")
        fd,path=tempfile.mkstemp(prefix=".plan-",dir=self.root)
        try:
            with os.fdopen(fd,"wb") as file:
                file.write(data)
                file.flush();os.fsync(file.fileno())
            os.replace(path,self.root/name)
            d=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            try:os.fsync(d)
            finally:os.close(d)
        finally:
            try:os.unlink(path)
            except FileNotFoundError:pass
    def _load(self,name):
        request=self._read(name,MAX_PREVIEW_BYTES)
        if request is None:return None
        x=require_activatable(request)
        if request!=x["request"]:raise ValueError("noncanonical saved active plan")
        return x
    def active(self):
        with self.lock:return self._load(ACTIVE)
    def stage(self,request):
        with self.lock:
            x=require_activatable(request)
            self._write(PENDING,x["request"],MAX_PREVIEW_BYTES)
            return x
    def candidate(self):
        with self.lock:
            x=self._load(PENDING)
            if x is None:raise ValueError("no staged plan")
            return x
    def commit(self,expected):
        with self.lock:
            x=self.candidate()
            if x["preview"]["plan_id"]!=expected:raise ValueError("staged plan changed")
            self._write(ACTIVE,x["request"],MAX_PREVIEW_BYTES)
    def discard(self):
        with self.lock:
            self._root()
            (self.root/PENDING).unlink(missing_ok=True)
    def library(self):
        with self.lock:
            value=self._read(LIBRARY,MAX_LIBRARY)
            if value is None:return {}
            if not isinstance(value,dict) or len(value)>MAX_NAMED:raise ValueError("invalid plan library")
            if any(plan_name(key)!=key for key in value):raise ValueError("invalid plan library name")
            for v in value.values():
                if validate(v)["request"]!=v:raise ValueError("invalid saved plan")
            return value
    def save(self,name,request):
        with self.lock:
            saved=self.library()
            name=plan_name(name)
            if name not in saved and len(saved)>=MAX_NAMED:raise ValueError("named plan library full")
            saved[name]=validate(request)["request"]
            self._write(LIBRARY,saved,MAX_LIBRARY)
    def delete(self,name):
        with self.lock:
            saved=self.library()
            if plan_name(name) not in saved:raise ValueError("unknown plan")
            del saved[name]
            self._write(LIBRARY,saved,MAX_LIBRARY)

def has_ais(config):
    return any(r["kind"]=="digital" and r["frequency_hz"] in (161975000,162025000) for r in config["routes"])

def launch_descriptor(which,store=None):
    if which not in ("active","candidate"):raise ValueError("invalid launch plan")
    store=store or PlanStore()
    info=store.active() if which=="active" else store.candidate()
    config=info["preview"] if info else FACTORY
    return config["lo_hz"],int(info["request"]["allow_extended_tuning"] if info else True),int(has_ais(config)),int(info is not None)

def main():
    if len(sys.argv)!=3 or sys.argv[1]!="launch":return 2
    try:print(*launch_descriptor(sys.argv[2]))
    except (OSError,ValueError,TypeError,KeyError) as e:
        print("PMW plan: "+str(e),file=sys.stderr);return 2
    return 0
if __name__=="__main__":raise SystemExit(main())
