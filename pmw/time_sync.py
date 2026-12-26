"""Receive-only operator-authorized AIS time; clock mapping, not kernel settime.

Admin monitor processes bounded CRC-checked samples away from DMA ingestion.
The UTC anchor is persisted within the current kernel boot only.
"""
import json
import os
import re
import stat
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from .recording_clock import clock_sample

PATH = Path('/run/pmw-bench/time-anchor.json')
MIN_UTC = 946684800000
MAX_UTC = 4102444800000
MAX_BYTES = 2048
TOLERANCE_MS = 3000

def utc_ms(year, month, day, hour, minute, second):
    if not 2000 <= year < 2100:
        raise ValueError('unsupported date')
    return int(datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc).timestamp()*1000)

def stamp(utc, source, mmsi=None, kind=None):
    ref = clock_sample()
    if ref is None:return None
    return dict(ref, utc_ms=utc, source=source, mmsi=mmsi, message_type=kind)

def valid_sample(value, ref):
    if not isinstance(value,dict) or not ref:return False
    if value.get('clock_boot_id')!=ref['clock_boot_id']:return False
    t,m=value.get('utc_ms'),value.get('monotonic_ms')
    if type(t) is not int or not MIN_UTC<=t<MAX_UTC or type(m) is not int or not 0<=m<=ref['monotonic_ms']:return False
    src=value.get('source')
    if src=='nmea':return value.get('mmsi') is None and value.get('message_type') is None
    return src=='ais' and isinstance(value.get('mmsi'),str) and re.fullmatch(r'[0-9]{9}',value['mmsi']) is not None and value['mmsi']!='000000000' and value.get('message_type') in (4,11)

def anchor_read(path=PATH, ref=None):
    ref=clock_sample() if ref is None else ref
    try:
        # Fixed path, bounded regular file, no symlink following.
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            s=os.fstat(f.fileno())
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077 or s.st_nlink!=1 or s.st_size>MAX_BYTES:return None
            raw=f.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:return None
        a=json.loads(raw)
        if not valid_sample(a,ref) or type(a.get('count')) is not int or not 1<=a['count']<=1000000:return None
        return a
    except (OSError,ValueError,TypeError,RecursionError):return None

class TimeSync:
    def __init__(self,path=PATH,sample=clock_sample):
        self.path=Path(path);self.sample=sample;self.lock=threading.Lock()
        self.anchor=anchor_read(self.path,self.sample())
        self.armed=None;self.last_seen=-1;self.warning=None;self.reference=None
        self.last_nmea=-1
    def arm(self,reference=None):
        ref=self.sample()
        if ref is None:raise OSError('kernel clock unavailable')
        if reference is not None and (type(reference) is not int or not MIN_UTC<=reference<MAX_UTC):raise ValueError('invalid browser UTC')
        with self.lock:
            self.armed=ref['monotonic_ms'];self.last_seen=self.armed
            self.reference=reference;self.warning=None
    def cancel(self):
        with self.lock:self.armed=None;self.warning=None
    def reset(self):
        with self.lock:
            try:fd=os.open(self.path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            except FileNotFoundError:fd=None
            if fd is not None:
                try:
                    info=os.fstat(fd)
                    if info.st_uid!=os.geteuid() or info.st_mode&0o077:raise OSError("unsafe time directory")
                    try:os.unlink(self.path.name,dir_fd=fd)
                    except FileNotFoundError:pass
                finally:os.close(fd)
            self.anchor=None;self.armed=None;self.warning=None;self.last_nmea=-1
    def snapshot(self):
        with self.lock:
            ref=self.sample();a=self.anchor
            if a is not None and not valid_sample(a,ref):a=None
            elapsed=ref['monotonic_ms']-a['monotonic_ms'] if a else None
            return dict(armed=self.armed is not None,waiting=self.armed is not None and (a is None or a['monotonic_ms']<=self.armed),
                        anchor=dict(a) if a else None,
                        utc_now_ms=a['utc_ms']+elapsed if a else None,
                        age_ms=elapsed,warning=self.warning)
    def _save(self,a):
        self.path.parent.mkdir(mode=0o700,exist_ok=True)
        fd=os.open(self.path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        tmp=None
        try:
            s=os.fstat(fd)
            if s.st_uid!=os.geteuid() or s.st_mode&0o077:raise OSError('unsafe time directory')
            tmp='.time-anchor-'+uuid.uuid4().hex
            f=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
            with os.fdopen(f,'wb') as stream:stream.write(json.dumps(a,separators=(',',':'),allow_nan=False).encode())
            os.replace(tmp,self.path.name,src_dir_fd=fd,dst_dir_fd=fd)
            self.anchor=a
        finally:
            if tmp is not None:
                try:os.unlink(tmp,dir_fd=fd)
                except FileNotFoundError:pass
            os.close(fd)
    def observe(self,health):
        if not isinstance(health,dict):return
        ref=self.sample()
        if ref is None:return
        with self.lock:
            # Fresh checked RMC/ZDA from the explicitly configured receiver
            # takes priority. No GPS network access unless configured.
            nav=health.get('navigation_fix')
            gps=nav.get('utc_sample') if isinstance(nav,dict) else None
            fresh=valid_sample(gps,ref) and gps['source']=='nmea' and ref['monotonic_ms']-gps['monotonic_ms']<=15000
            try:
                if fresh and gps['monotonic_ms']>self.last_nmea:
                    old=self.anchor
                    count=min(1000000,old['count']+1) if old and old['source']=='nmea' else 1
                    self._save(dict(gps,count=count));self.last_nmea=gps['monotonic_ms'];self.warning=None
                if fresh or self.armed is None:return
                candidates=health.get('ais_time_samples',[])
                if not isinstance(candidates,list):return
                for item in sorted((i for i in candidates if valid_sample(i,ref) and i['source']=='ais'),key=lambda i:i['monotonic_ms']):
                    m=item['monotonic_ms']
                    if m<=self.last_seen:continue
                    self.last_seen=m
                    if ref['monotonic_ms']-m>15000:continue
                    old=self.anchor
                    first=old is None or old['source']!='ais' or old['monotonic_ms']<=self.armed
                    if not first:
                        delta=item['utc_ms']-(old['utc_ms']+m-old['monotonic_ms'])
                        if abs(delta)>TOLERANCE_MS:
                            self.warning='AIS %s: расхождение %.1f с; часы не изменены'%(item['mmsi'],delta/1000)
                            continue
                        # Require a later UTC second, not duplicated repeat.
                        if item['utc_ms']<=old['utc_ms']:continue
                    self._save(dict(item,count=1 if first else min(1000000,old['count']+1)))
                    self.warning=None
                    if self.reference is not None and abs(item['utc_ms']-(self.reference+m-self.armed))>60000:
                        self.warning='Полученное UTC отличается от часов браузера более чем на минуту. Проверьте дату.'
            except OSError:
                self.warning='Не удалось сохранить привязку времени в RAM'
