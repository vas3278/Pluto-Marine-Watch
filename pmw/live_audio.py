"""Volatile live PCM fanout; independent of archive retention and disk writes."""
from collections import deque
from itertools import islice
from threading import Condition
from time import monotonic_ns

class LiveAudio:
    def __init__(self, capacity=256):
        if capacity<1:
            raise ValueError("invalid capacity")
        self.records=deque(maxlen=capacity)
        self.cursor=0
        self.cv=Condition()
        self._retain_idle=True
        self._listeners=0

    def set_idle_retention(self,enabled):
        """Bench only: current-head live clients need no idle PCM backlog.
        Explicit older cursors still receive a GAP, not fabricated data."""
        with self.cv:
            self._retain_idle=bool(enabled)
            if not self._retain_idle and not self._listeners:self.records.clear()

    def subscribe(self,after=None):
        """Pin the live ring before choosing the current head, atomically."""
        with self.cv:
            if after is None:after=self.cursor
            if type(after) is not int or after<0 or after>self.cursor:
                raise ValueError("invalid live cursor")
            self._listeners+=1
            return after

    def unsubscribe(self):
        with self.cv:
            if self._listeners<=0:raise RuntimeError("live subscriber imbalance")
            self._listeners-=1
            if not self._retain_idle and not self._listeners:self.records.clear()

    def publish(self,frequency_hz,pcm,active):
        pcm=bytes(pcm)
        if len(pcm)%2 or len(pcm)>32000:
            raise ValueError("invalid live PCM block")
        with self.cv:
            self.cursor+=1
            if not self._retain_idle and not self._listeners:return
            self.records.append((self.cursor,frequency_hz,pcm,active,monotonic_ns()//1000000))
            self.cv.notify_all()

    def publish_many(self,blocks):
        if not blocks:
            return
        # The unlocked test is only a fast-path hint; subscription and
        # cursor advancement are serialized by the same condition lock.
        if not self._retain_idle and not self._listeners and isinstance(blocks,(list,tuple)):
            with self.cv:
                if not self._retain_idle and not self._listeners:
                    for _,pcm,_ in blocks:
                        pcm=bytes(pcm)
                        if len(pcm)%2 or len(pcm)>32000:
                            raise ValueError("invalid live PCM block")
                    self.cursor+=len(blocks)
                    return
        prepared=[]
        for frequency_hz,pcm,active in blocks:
            pcm=bytes(pcm)
            if len(pcm)%2 or len(pcm)>32000:
                raise ValueError("invalid live PCM block")
            prepared.append((frequency_hz,pcm,active))
        with self.cv:
            cursor=self.cursor
            if not self._retain_idle and not self._listeners:
                self.cursor=cursor+len(prepared)
                return
            published=monotonic_ns()//1000000
            self.records.extend((cursor+i,*record,published) for i,record in enumerate(prepared,1))
            self.cursor=cursor+len(prepared)
            self.cv.notify_all()

    def latest(self):
        with self.cv:
            return self.cursor

    def read(self,after,timeout=0.25):
        floor,rows=self.read_realtime(after,timeout)
        return floor,[r[:4] for r in rows]

    def read_realtime(self,after,timeout=0.25):
        with self.cv:
            self.cv.wait_for(lambda:self.cursor>after,timeout)
            floor=self.records[0][0]-1 if self.records else self.cursor
            # Retained cursors are contiguous. Near the live head, inspect
            # only unread rows instead of rescanning the entire ring.
            count=min(len(self.records),max(0,self.cursor-after))
            if count==len(self.records):
                return floor,list(self.records)
            rows=list(islice(reversed(self.records),count))
            rows.reverse()
            return floor,rows
