import json,unittest
from unittest.mock import patch
from pmw.ingest_timing import IngestTiming,HISTORY
from pmw.dma_ingest_native import consume_native

class FakeClocks:
    def __init__(self):self.wall=self.cpu=self.proc=0
    def step(self,wall,cpu=None,proc=None):
        self.wall+=wall;self.cpu+=wall if cpu is None else cpu;self.proc+=wall if proc is None else proc
    def patches(self):
        return patch.multiple("pmw.ingest_timing",monotonic_ns=lambda:self.wall,
                              thread_time_ns=lambda:self.cpu,process_time_ns=lambda:self.proc)

def status(r,d,err=0):
    return dict(dma_reader_pages_read=r,dma_reader_pages_delivered=d,
                dma_reader_queued=r-d,dma_reader_high_water=r-d,dma_reader_sticky_errno=err)

class TimingTests(unittest.TestCase):
    def test_bounded_history_fault(self):
        clock=FakeClocks()
        with clock.patches():
            t=IngestTiming();t.reader_update(status(0,0))
            for n in range(1,70):
                clock.step(200_000_000,20_000_000,30_000_000)
                t.pages=n*9;t.add("ais_feed",5_000_000,4_000_000);t.reader_update(status(n*10,n*9))
            snap=t.snapshot()
            self.assertEqual(len(snap["queue_history"]),HISTORY)
            self.assertEqual(snap["queue_history"][-1][1:5],(10,9,9,69))
            clock.step(50_000_000);t.native_fault(status(700,630,105))
            first=t.snapshot()
            self.assertEqual(first["first_fault"]["errno"],105)
            t.add("finalize",1_000_000,1000);t.reader_update(status(700,700,105),force=True)
            after=t.snapshot()
            self.assertEqual(first["queue_history"],after["queue_history"])
            self.assertEqual(first["first_fault"],after["first_fault"])
            self.assertLess(len(json.dumps(after)),12000)
    def test_sqlite_exclusive_wall_cpu(self):
        clock=FakeClocks()
        with clock.patches():
            t=IngestTiming();start=t.start_stage();clock.step(10_000_000,4_000_000)
            t.sqlite(6_000_000,10,2,2,1000,3_000_000)
            t.finish_stage("native_feed_audio_capture",start)
            s=t.snapshot()["stages"]
            self.assertEqual(s["native_feed_audio_capture"]["total_us"],4000)
            self.assertEqual(s["native_feed_audio_capture"]["thread_cpu_us"],1000)
            self.assertEqual(s["sqlite_batch"]["thread_cpu_us"],3000)
    def test_sample_stride_and_exact_page_wall(self):
        clock=FakeClocks()
        with clock.patches():
            t=IngestTiming()
            for page in range(30):
                t.begin_page()
                start=t.start_stage()
                clock.step(1_000_000)
                t.finish_stage("parse",start)
                clock.step(2_000_000)
                t.finish_page();t.pages+=1
            s=t.snapshot()
            self.assertEqual(s["stages"]["parse"]["count"],2)
            self.assertEqual(s["page_wall_total_us"],90000)
            self.assertEqual(s["page_wall_max_us"],3000)
    def test_native_stage_and_fault(self):
        clock=FakeClocks()
        class Lib:
            def pmw_native_new(self,*args):return 1
            def pmw_native_free(self,*args):clock.step(1_000)
            def pmw_native_iq(self,*args):return 1
            def pmw_native_feed(self,*args):clock.step(1_000_000,500_000);return None
            def pmw_native_finish(self,*args):return None
        class AIS:
            def feed(self,page):clock.step(2_000_000,1_000_000)
            def finish(self):pass
            def close(self):clock.step(1000)
        class Capture:
            def attach(self,*a):pass
            def tick(self,finish=False):clock.step(3_000_000 if not finish else 1_000_000)
        with clock.patches():
            t=IngestTiming();calls=[]
            def pages():
                yield b"data"
                raise ValueError("injected corruption")
            with self.assertRaisesRegex(ValueError,"injected corruption"):
                consume_native(Lib(),pages(),dict(routes=[{"kind":"digital"}],hop=256),lambda *a:None,calls.append,lambda *a:None,ais=AIS(),capture=Capture(),timing=t)
            s=t.snapshot();self.assertEqual(s["stages"]["ais_feed"]["total_us"],2000)
            self.assertEqual(s["stages"]["native_feed_audio_capture"]["total_us"],1000)
            self.assertEqual(s["stages"]["capture_tick"]["total_us"],3000)
            self.assertEqual(s["first_fault"]["reason"],"injected corruption")
            self.assertIsNone(s["first_reader_fault"])

if __name__=="__main__":unittest.main()
