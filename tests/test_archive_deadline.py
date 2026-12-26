"""Recovered source candidate tests: no FPGA, ARM binary or actual device."""
import errno
import hashlib
import itertools
from pathlib import Path
import struct
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from pmw.receiver_log import ReceiverLog
from pmw.receiver_service import ReceiverService
from pmw.plan_builder import factory_request
from pmw.dma_page_reader_native import NativePageStream
from pmw.dma_pages import PAGE_MAGIC

class Clock:
    def __init__(self):self.now=0.
    def __call__(self):return self.now

class Pages:
    def __init__(self,n,clock):
        self.n=n;self.i=0;self.clock=clock
    def read(self,n):
        if self.i>=self.n:return b""
        self.clock.now=self.i/368
        data=struct.pack("<QQ",PAGE_MAGIC,self.i)+bytes(n-16)
        self.i+=1
        return data

class NativePages(Pages,NativePageStream):
    before_wait=None
    def read(self,n):
        if self.before_wait is not None:self.before_wait(self.POLL_MS)
        return super().read(n)

class ArchiveDeadline(unittest.TestCase):
    def simulate(self,batched,seconds,sparse=False,fault=False):
        shm=Path("/dev/shm")
        root=shm if shm.exists() else None
        with tempfile.TemporaryDirectory(dir=root) as d:
            log=ReceiverLog(Path(d)/"ring",16000000,64000000,16000000)
            writer=log.ingest_writer()
            stats=[];writer.telemetry=lambda *row:stats.append(row)
            svc=ReceiverService(log,factory_request(standard_capacity=30),standard_capacity=30)
            svc.boot_id="boot";svc.audio.boot_id="boot";svc.audio.log=writer
            voice=[i for i,r in enumerate(svc.routes) if r["kind"]=="voice"]
            clock=Clock();source=(NativePages if batched else Pages)(seconds*368,clock)
            t=time.process_time()
            def consume(_,pages,config,pcm,iq,metric,**kw):
                for page_i,page in enumerate(pages):
                    for k in range(page_i*2400//368,(page_i+1)*2400//368):
                        ch=voice[k%24];index=k//24*160
                        active=not sparse or (ch==voice[0] and 1600<=index<12000)
                        pcm(ch,index,b"\x00\x01"*160,active)
                    kw["on_page_end"]()
                return not fault
            with patch("pmw.receiver_log.monotonic",clock),patch("pmw.audio_events.uuid.uuid4",side_effect=lambda n=itertools.count(1):uuid.UUID(int=next(n))):
                result=svc._consume_native_pages(consume,None,source,writer)
                svc.audio.close(fault=not result)
                writer.close()
            elapsed=time.process_time()-t
            bounds=log.bounds();h=hashlib.sha256()
            with log.connect() as db:
                for cursor,record in db.execute("SELECT cursor,record FROM receiver_log ORDER BY cursor"):
                    h.update(record)
            tx=[r for r in stats if r[1]]
            durations=sorted(r[0]/1e6 for r in tx)
            out=dict(tx=len(tx),records=sum(r[1] for r in tx),evicted=sum(r[2] for r in tx),
                p95_ms=round(durations[int(.95*(len(durations)-1))],3) if durations else 0,
                max_ms=round(max(durations,default=0),3),process_cpu_s=round(elapsed,3),
                bounds=bounds,sha256=h.hexdigest(),pcm_blocks=svc.blocks)
            return out
    def compare(self,seconds,sparse=False,fault=False):
        a=self.simulate(False,seconds,sparse,fault);b=self.simulate(True,seconds,sparse,fault)
        print("page_flush",a,"deadline_batch",b)
        for key in ("records","evicted","bounds","sha256","pcm_blocks"):self.assertEqual(a[key],b[key],key)
        self.assertLessEqual(b["tx"],a["tx"])
        return a,b
    def test_all_open_quota_full(self):
        a,b=self.compare(30)
        self.assertGreater(a["evicted"],0)
        self.assertLess(b["tx"],a["tx"]*.5)
    def test_sparse_and_fault_prefix(self):
        self.compare(2,sparse=True)
        self.compare(2,sparse=False,fault=True)
    def test_idle_deadline_inside_native_reader(self):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring",100000)
            writer=log.ingest_writer();clock=Clock()
            stream=NativePageStream.__new__(NativePageStream)
            stream.stop_requested=lambda:False;stream.before_wait=writer.wait_timeout_ms
            stream.n=0;stream.handle=1;stream.stat=[0]*9
            stream.buf=type("Buffer",(),{"raw":b"x"*8192})()
            stream._emit_stats=lambda:None
            calls=[]
            class FakeLib:
                def pmw_page_reader_get(self,handle,buf,ms):
                    calls.append(ms)
                    if len(calls)==1:
                        clock.now+=ms/1000
                        return -errno.EAGAIN
                    return 1
            stream.lib=FakeLib()
            with patch("pmw.receiver_log.monotonic",clock):
                writer.append({"frequency_hz":1,"event_id":"x","type":"DATA"},b"x")
                self.assertEqual(log.bounds()["latest"],0)
                self.assertEqual(stream.read(8192),b"x"*8192)
                self.assertEqual(calls,[20,25])
                self.assertEqual(log.bounds()["latest"],1)
                writer.close()

if __name__=="__main__":unittest.main()
