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
        self._capacity=capacity
        self._cutoffs={}
        self._route_generations={}
        self._selected={}  # frequency -> [listeners, dropped cursor, bounded rows]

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

    def subscribe_selected(self,frequency):
        """Current-head single-route subscriber; never pin other routes."""
        with self.cv:
            if frequency not in self._selected:
                self._selected[frequency]=[0,self.cursor,deque(maxlen=self._capacity)]
            self._selected[frequency][0]+=1
            return self.cursor

    def unsubscribe_selected(self,frequency):
        with self.cv:
            st=self._selected[frequency]
            st[0]-=1
            if not st[0]:del self._selected[frequency]

    def read_selected(self,frequency,after,timeout=.25):
        with self.cv:
            st=self._selected[frequency]
            rows=st[2]
            self.cv.wait_for(lambda:bool(rows and rows[-1][0]>after),timeout)
            # Global cursors are sparse here; unrelated routes are not losses.
            unread=[]
            for row in reversed(rows):
                if row[0]<=after:break
                unread.append(row)
            unread.reverse()
            return st[1],unread

    def publish(self,frequency_hz,pcm,active):
        self.publish_many(((frequency_hz,pcm,active),))

    def publish_many(self,blocks):
        if not blocks:return
        # No PCM retention or allocation while an idle bench has no listeners.
        if not self._retain_idle and not self._listeners and not self._selected and isinstance(blocks,(list,tuple)):
            with self.cv:
                if not self._retain_idle and not self._listeners and not self._selected:
                    for _,pcm,_ in blocks:
                        pcm=bytes(pcm)
                        if len(pcm)%2 or len(pcm)>32000:
                            raise ValueError("invalid live PCM block")
                    self.cursor+=len(blocks)
                    return
        # Validate before advancing cursors, including on idle paths.
        prepared=[]
        for frequency_hz,pcm,active in blocks:
            pcm=bytes(pcm)
            if len(pcm)%2 or len(pcm)>32000:
                raise ValueError("invalid live PCM block")
            prepared.append((frequency_hz,pcm,active))
        with self.cv:
            cursor=self.cursor; self.cursor+=len(prepared)
            retain=self._retain_idle or self._listeners
            selected=self._selected
            if not retain and not selected:return
            published=monotonic_ns()//1000000
            wake=False
            for i,record in enumerate(prepared,1):
                st=selected.get(record[0])
                if not retain and st is None:continue
                row=(cursor+i,*record,published)
                if retain:self.records.append(row)
                if st is not None:
                    rows=st[2]
                    if len(rows)==self._capacity:st[1]=rows[0][0]
                    rows.append(row)
                wake=True
            if wake:self.cv.notify_all()

    def discard_selected(self,frequency):
        with self.cv:
            self._cutoffs[frequency]=self.cursor
            self._route_generations[frequency]=self._route_generations.get(frequency,0)+1
            st=self._selected.get(frequency)
            if st is not None:
                st[1]=self.cursor
                st[2].clear()
            self.cv.notify_all()

    def route_generation(self,frequency):
        return self._route_generations.get(frequency,0)

    def is_current(self,frequency,cursor):
        return cursor>self._cutoffs.get(frequency,-1)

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
