"""Volatile live PCM fanout; independent of archive retention and disk writes."""
from collections import deque
from threading import Condition
from time import monotonic

class LiveAudio:
    def __init__(self, capacity=256):
        if capacity<1:
            raise ValueError("invalid capacity")
        self.records=deque(maxlen=capacity)
        self.cursor=0
        self.cv=Condition()

    def publish(self,frequency_hz,pcm,active):
        pcm=bytes(pcm)
        if len(pcm)%2 or len(pcm)>32000:
            raise ValueError("invalid live PCM block")
        with self.cv:
            self.cursor+=1
            self.records.append((self.cursor,frequency_hz,pcm,active))
            self.cv.notify_all()

    def latest(self):
        with self.cv:
            return self.cursor

    def read(self,after,timeout=0.25):
        with self.cv:
            self.cv.wait_for(lambda:self.cursor>after,timeout)
            floor=self.records[0][0]-1 if self.records else self.cursor
            return floor,[r for r in self.records if r[0]>after]
