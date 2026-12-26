"""Operator-supplied fixed WGS84 reference point, never a live GPS fix."""
import json
import math
import os
from pathlib import Path
import stat
import threading
import uuid

PATH = Path("/run/pmw-bench/manual-navigation.json")
MAX_BYTES = 256


def position(lat,lon):
    for value,limit in ((lat,90),(lon,180)):
        # No bool, string coercion, NaN, infinity, or rounding.
        if type(value) not in (int,float) or not -limit<=value<=limit:
            raise ValueError("invalid latitude or longitude")
        if not math.isfinite(value):
            raise ValueError("invalid latitude or longitude")
    return {"lat":float(lat),"lon":float(lon)}


def fix(point=None,source="none",live=None):
    """Manual reference supplies only position; fresh NMEA may override it.

    A future NMEA adapter must explicitly provide freshness on every field.
    No unqualified or stale value is used, even if numerically valid.
    """
    live=live if isinstance(live,dict) else {}
    if live.get("source")=="nmea" and live.get("position_fresh") is True and live.get("valid") is True:
        try:
            p=position(live["position"]["lat"],live["position"]["lon"])
        except (KeyError,TypeError,ValueError):
            pass
        else:
            point=p;source="nmea"
    actual=live.get("source")=="nmea"
    result=dict(valid=point is not None,position=dict(point) if point is not None else None,
                source=source,position_source=source,position_valid=point is not None,
                position_fresh=point is not None and source=="nmea")
    for key,fresh,high in (("magnetic_heading","heading_fresh",360),("true_heading","true_heading_fresh",360),
                          ("cog","cog_fresh",360),("sog","sog_fresh",200)):
        value=live.get(key)
        ok=(actual and live.get(fresh) is True and type(value) in (int,float)
            and 0<=value<=high and math.isfinite(value))
        result[key]=float(value)%360 if ok and high==360 else float(value) if ok else None
        result[fresh]=bool(ok)
    if actual and isinstance(live.get("utc_sample"),dict):
        result["utc_sample"]=dict(live["utc_sample"])
    return result


class ManualNavigation:
    def __init__(self,path=PATH):
        self.path=Path(path)
        self.lock=threading.Lock()
        self._fingerprint=None
        self._point=None

    def _directory(self,create=False):
        if create:
            try:self.path.parent.mkdir(mode=0o700)
            except FileExistsError:pass
        fd=os.open(self.path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        st=os.fstat(fd)
        if st.st_uid!=os.geteuid() or st.st_mode&0o077:
            os.close(fd);raise OSError("unsafe manual navigation directory")
        return fd

    @staticmethod
    def _finger(st):
        if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1
                or st.st_mode&0o077 or st.st_size>MAX_BYTES):
            raise OSError("unsafe manual navigation file")
        return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)

    def snapshot(self):
        with self.lock:
            fd=None
            try:
                fd=self._directory()
                stamp=self._finger(os.stat(self.path.name,dir_fd=fd,follow_symlinks=False))
                if stamp!=self._fingerprint:
                    f=os.open(self.path.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
                    with os.fdopen(f,"rb") as stream:
                        actual=self._finger(os.fstat(stream.fileno()))
                        data=stream.read(MAX_BYTES+1)
                    if actual!=stamp or len(data)>MAX_BYTES:
                        raise ValueError("manual navigation changed")
                    row=json.loads(data)
                    if not isinstance(row,dict) or set(row)!={"position"}:
                        raise ValueError("invalid manual navigation file")
                    p=row["position"]
                    if p is not None and (not isinstance(p,dict) or set(p)!={"lat","lon"}):
                        raise ValueError("invalid manual position")
                    self._point=None if p is None else position(p["lat"],p["lon"])
                    self._fingerprint=stamp
            except (OSError,ValueError,TypeError,RecursionError):
                self._point=None;self._fingerprint=None
            finally:
                if fd is not None:os.close(fd)
            return fix(self._point,"manual" if self._point is not None else "none")

    def write(self,point):
        if point is not None:point=position(point["lat"],point["lon"])
        data=json.dumps({"position":point},allow_nan=False,separators=(",",":")).encode()
        with self.lock:
            fd=self._directory(create=True);tmp=None
            try:
                try:self._finger(os.stat(self.path.name,dir_fd=fd,follow_symlinks=False))
                except FileNotFoundError:pass
                tmp=".manual-navigation-"+uuid.uuid4().hex
                f=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
                with os.fdopen(f,"wb") as stream:
                    stream.write(data)
                os.replace(tmp,self.path.name,src_dir_fd=fd,dst_dir_fd=fd)
                self._fingerprint=None
            finally:
                if tmp is not None:
                    try:os.unlink(tmp,dir_fd=fd)
                    except FileNotFoundError:pass
                os.close(fd)
