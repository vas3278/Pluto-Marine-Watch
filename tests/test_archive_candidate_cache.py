"""Exact list cache parity across append, prefix eviction, generation, HTTP."""
import sys as _sys, unittest as _unittest
if _sys.platform != "linux":
    raise _unittest.SkipTest("Linux-only Pluto admin/SQLite gate")
import json, tempfile, threading, time, unittest, urllib.request, urllib.error
from pathlib import Path
from contextlib import closing
from pmw.receiver_log import ReceiverLog, CursorExpired
from pmw.local_archive import LocalArchive, ReceiverBusy
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer
from pmw.archive_clear import _clear_with_lock, _private_directory

class CacheTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.log=ReceiverLog(self.root/"ring",16_000_000)
        self.view=LocalArchive(self.log,"p",[]);self.writer=self.log.ingest_writer()
        self.addCleanup(self.writer.close)
    def row(self,event,sequence,freq=None,writer=None):
        f=freq or (156800000+event%2*25000)
        h=dict(event_id=str(event),device_id="p",boot_id="boot",frequency_hz=f,channel=event%2,
               type="EVENT_START" if sequence==0 else "AUDIO",sequence=sequence,monotonic_sample_index=max(0,sequence-1)*1024)
        if sequence:h.update(codec="pcm_s16le",sample_rate_hz=16000,channels=1)
        (writer or self.writer).append(h,bytes(2048) if sequence else b"")
    def oracle(self,frequency=None,limit=30):
        # Independent old scan plus fresh inspector per snapshot, no caching.
        view=LocalArchive(self.log,"p",[])
        with closing(self.log.connect()) as db,db:
            db.execute("BEGIN")
            ids=db.execute("SELECT event_id FROM receiver_log WHERE (? IS NULL OR frequency_hz=?) GROUP BY event_id ORDER BY MAX(cursor) DESC LIMIT ?",(frequency,frequency,limit)).fetchall()
        return [s for (e,) in ids if (s:=view.summary(e))]
    def assert_parity(self):
        for freq in (None,156800000,156825000):
            for limit in (3,30):
                self.assertEqual(self.view.list(freq,limit),self.oracle(freq,limit))
    def test_quota_tail_eviction_clear_and_pressure(self):
        for n in range(310):
            for e in range(24):self.row(e,n)
        self.writer.flush()
        self.assertGreater(self.log.bounds()["floor"],0)
        self.assert_parity()
        # More unique than limit, reused IDs, cross-frequency corrupt row,
        # eviction of omitted IDs and candidate reorder.
        for e in range(24,60):self.row(e,0)
        self.row(0,310,156825000);self.writer.flush();self.assert_parity()
        for n in range(1,270):
            for e in range(24,60):self.row(e,n)
        self.writer.flush();self.assert_parity()
        self.view.should_yield=lambda:True
        with self.assertRaises(ReceiverBusy):self.view.list()
        self.view.should_yield=lambda:False
        self.writer.close();self.writer=self.log.ingest_writer();self.writer.close()
        lock=self.root/"lock";lock.write_text("test")
        old=self.log.bounds()["latest"]
        _clear_with_lock(self.root/"ring",lock,_private_directory)
        self.assertEqual(self.view.list(),[])
        with self.assertRaises(CursorExpired):self.log.event_starts(0)
        self.assertEqual(self.log.event_starts(old),([],old))
        self.log.append(dict(event_id="0",frequency_hz=156800000,type="EVENT_START",monotonic_sample_index=1,sequence=0))
        self.assert_parity()
        self.assertEqual(self.view.list()[0]["start_sample"],1)
    def test_http_and_concurrent_snapshot(self):
        for e in range(24):self.row(e,0)
        self.writer.flush()
        state=dict(radio="adapter_connected",dma_reader_backend="native",dma_reader_queued=0,dma_reader_stats_age_ms=1)
        srv=BoundedHTTPServer(("127.0.0.1",0),handler(self.log,receiver_priority=True,
            status_provider=lambda:state),quiet_requests=True)
        thread=threading.Thread(target=srv.serve_forever);thread.start()
        self.addCleanup(srv.server_close);self.addCleanup(thread.join);self.addCleanup(srv.shutdown)
        url=f"http://127.0.0.1:{srv.server_port}/api/v1/desktop/events"
        def req():
            with urllib.request.urlopen(url,timeout=3) as r:return json.load(r)
        self.assertEqual(req(),self.oracle())
        errors=[];self.writer.close()
        def produce():
            writer=self.log.ingest_writer()
            try:
                for n in range(1,30):
                    for e in range(24):self.row(e,n,writer=writer)
                    writer.flush()
            except Exception as e:errors.append(e)
            finally:writer.close()
        writer=threading.Thread(target=produce);writer.start()
        for _ in range(12):
            rows=req()
            self.assertEqual(len(rows),24)
            self.assertEqual(len({r["id"] for r in rows}),24)
            self.assertTrue(all(r["status"]=="open" for r in rows))
        writer.join();self.assertFalse(errors)
        self.assertEqual(req(),self.oracle())
        state["dma_reader_queued"]=64
        with self.assertRaises(urllib.error.HTTPError) as err:req()
        self.assertEqual(err.exception.code,503)
