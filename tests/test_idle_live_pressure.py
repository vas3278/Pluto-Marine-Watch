"""Bench: live PCM only retained while a listener exists, pressure path independent."""
import tempfile,unittest,threading,urllib.request,urllib.error,time
from pathlib import Path
from pmw.live_audio import LiveAudio
from pmw.receiver_service import ReceiverService
from pmw.receiver_log import ReceiverLog
from pmw.plan_builder import factory_request
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer

class IdleLiveTests(unittest.TestCase):
    def test_idle_cursor_gap_and_subscribe(self):
        live=LiveAudio(16)
        live.set_idle_retention(False)
        live.publish_many([(156800000,b'\x00\x01',False)]*4)
        live.publish(156800000,b'',False)
        self.assertEqual(live.latest(),5)
        self.assertEqual(live.read(0,0),(5,[]))
        with self.assertRaises(ValueError):live.subscribe(6)
        self.assertEqual(live.subscribe(),5)
        live.publish_many([(156800000,b'\x00\x01',True)]*3)
        floor,rows=live.read(5,0)
        self.assertEqual(floor,5)
        self.assertEqual([x[0] for x in rows],[6,7,8])
        self.assertEqual(live.subscribe(6),6)
        live.unsubscribe();live.publish(156800000,b'',False)
        self.assertEqual(len(live.records),4)
        live.unsubscribe()
        self.assertEqual(live.read(8,0),(9,[]))
        live.publish(156800000,b'',False)
        self.assertEqual(live.subscribe(),10)
        live.unsubscribe()
        with self.assertRaises(ValueError):live.publish_many([(156800000,b'x',True)])
        self.assertEqual(live.latest(),10)
    def test_default_keeps_existing_retention(self):
        live=LiveAudio(4)
        live.publish_many([(1,b'\x00\x00',False)]*2)
        self.assertEqual(live.subscribe(),2);live.unsubscribe()
        self.assertEqual(len(live.read(0,0)[1]),2)
    def test_bench_idle_http_current_head_and_old_cursor(self):
        from protocol.framing import read_frame
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring",100000)
            live=LiveAudio(16);live.set_idle_retention(False)
            f=156800000;plan={"channels":[dict(frequency_hz=f,mode="NFM",channel=16)],"status":"test"}
            live.publish(f,b"\x01\x00",True)
            server=BoundedHTTPServer(("127.0.0.1",0),handler(log,channel_plan=plan,live=live,tail_seconds=.35),quiet_requests=True)
            t=threading.Thread(target=server.serve_forever);t.start()
            base=f"http://127.0.0.1:{server.server_port}/api/v1/listen?frequency_hz={f}"
            def first(r):
                h,p=read_frame(r)
                while h["type"]=="LIVE_CURSOR":h,p=read_frame(r)
                return h,p
            try:
                with urllib.request.urlopen(base+"&realtime=1",timeout=2) as r:
                    live.publish(f,b"\x02\x00",True)
                    h,p=first(r);self.assertEqual((h["cursor"],p),(2,b"\x02\x00"))
                    self.assertLessEqual(h["age_ms"],250);r.read()
                until=time.monotonic()+1
                while live.records and time.monotonic()<until:time.sleep(.01)
                self.assertEqual(len(live.records),0)
                live.publish(f,b"\x03\x00",True)
                with urllib.request.urlopen(base+"&after=1",timeout=2) as r:
                    h,_=first(r);self.assertEqual((h["type"],h["cursor"]),("GAP",3));r.read()
            finally:server.shutdown();t.join();server.server_close()
    def test_archive_read_only_wal_and_short_busy_reply(self):
        import sqlite3
        from contextlib import closing
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring with space",16000000,64000000)
            with closing(log.connect_read()) as ro:
                self.assertEqual(ro.execute("PRAGMA query_only").fetchone()[0],1)
                self.assertEqual(ro.execute("PRAGMA busy_timeout").fetchone()[0],250)
                with self.assertRaises(sqlite3.OperationalError):ro.execute("UPDATE receiver_state SET used=1")
                ro.rollback()
                with closing(log.connect()) as wr:
                    wr.execute("BEGIN IMMEDIATE")
                    wr.execute("UPDATE receiver_state SET used=123")
                    self.assertEqual(ro.execute("SELECT used FROM receiver_state").fetchone()[0],0)
                    wr.commit()
                self.assertEqual(ro.execute("SELECT used FROM receiver_state").fetchone()[0],123)
            e=sqlite3.OperationalError("locked");e.sqlite_errorcode=sqlite3.SQLITE_BUSY
            server=BoundedHTTPServer(("127.0.0.1",0),handler(log),quiet_requests=True)
            t=threading.Thread(target=server.serve_forever);t.start()
            try:
                with patch.object(log,"connect_read",side_effect=e):
                    with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/api/v1/events",timeout=1)
                    self.assertEqual(err.exception.code,503)
                    self.assertEqual(err.exception.headers["Retry-After"],"1")
            finally:server.shutdown();t.join();server.server_close()
    def test_pressure_provider_does_not_call_full_health(self):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/'archive',16000000)
            svc=ReceiverService(log,factory_request(standard_capacity=30),standard_capacity=30,native_dma_path=None)
            svc.state='adapter_connected'
            svc._reader_health={'dma_reader_backend':'native','dma_reader_queued':100}
            svc._reader_health_ns=time.monotonic_ns()
            def forbidden():raise AssertionError('full health must not be used by pressure guard')
            server=BoundedHTTPServer(('127.0.0.1',0),handler(log,status_provider=forbidden,pressure_provider=svc.pressure_snapshot,receiver_priority=True),quiet_requests=True)
            t=threading.Thread(target=server.serve_forever);t.start()
            try:
                base='http://127.0.0.1:'+str(server.server_port)
                with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(base+'/api/v1/events',timeout=3)
                self.assertEqual(err.exception.code,503)
                svc._reader_health={'dma_reader_backend':'native','dma_reader_queued':0}
                svc._reader_health_ns=time.monotonic_ns()
                with urllib.request.urlopen(base+'/api/v1/events',timeout=3) as r:self.assertEqual(r.status,200)
            finally:server.shutdown();t.join();server.server_close()
