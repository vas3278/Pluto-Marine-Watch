"""Owner-bound live clear, no receiver stop, no second SQLite writer."""
import http.client
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from pmw.archive_control import create_authority,read_authority
from pmw.receiver_log import ReceiverLog,CursorExpired
from pmw.receiver_service import ReceiverService,monotonic_ns
from pmw.plan_builder import factory_request
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer
from pmw.local_archive import LocalArchive
from protocol.framing import decode

class LiveClear(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)
        self.log=ReceiverLog(self.path/"ring.sqlite",16000000)
        self.s=ReceiverService(self.log,factory_request(standard_capacity=30),standard_capacity=30,native_dma_path=None)
        self.writer=self.log.ingest_writer();self.addCleanup(self.writer.close)
        self.s.audio.log=self.writer;self.s._archive_writer=self.writer
        self.s.state="adapter_connected";self.s.dma_backend="native";self.s._clear_authorized=True
        self.s._reader_health={"dma_reader_backend":"native","dma_reader_queued":0}
        self.s._reader_health_ns=monotonic_ns()
        self.ch=next(iter(self.s.audio.frequencies))
        self.w=LocalArchive(self.log,"pluto",self.s.routes)
    def accept(self,token):
        self.s.audio.ingest(self.ch,0,b"\x01\x00"*1600,True)
        self.writer.flush()
        self.s.audio.ingest(self.ch,1600,b"\x02\x00"*800,True) # pending PCM
        old=self.log.archive_id;boot=self.s.boot_id
        floor=self.log.bounds()["latest"]
        # Real HTTP receiver service (loopback only internal authority).
        machine=BoundedHTTPServer(("127.0.0.1",0),handler(self.log,machine_only=True,internal_clear=(token,self.s.boot_id,self.s.request_archive_clear)),quiet_requests=True)
        worker=threading.Thread(target=machine.serve_forever);worker.start()
        self.addCleanup(machine.server_close);self.addCleanup(worker.join);self.addCleanup(machine.shutdown)
        def post(t,b):
            c=http.client.HTTPConnection("127.0.0.1",machine.server_port,timeout=3)
            try:
                c.request("POST","/internal/archive-clear",body=b"",headers={"X-PMW-Internal":t,"X-PMW-Boot":b})
                r=c.getresponse();return r.status,json.loads(r.read())
            finally:c.close()
        self.assertEqual(post("wrong",self.s.boot_id)[0],403)
        self.assertEqual(post(token,"old")[0],403)
        self.assertEqual(self.log.archive_id,old)
        result=[]
        requester=threading.Thread(target=lambda:result.append(post(token,self.s.boot_id)));requester.start()
        for _ in range(1000):
            if self.s._clear_request is not None:break
            time.sleep(.001)
        self.assertIsNotNone(self.s._clear_request)
        self.s._reader_health_ns=monotonic_ns()
        self.s._service_archive_clear(self.writer);requester.join(3)
        self.assertFalse(requester.is_alive())
        self.assertEqual(result[0][0],200)
        self.assertEqual(result[0][1]["state"],"cleared")
        self.assertNotEqual(self.log.archive_id,old)
        self.assertEqual(self.log.bounds()["floor"],floor)
        self.assertEqual(self.log.bounds()["used_bytes"],0)
        self.assertEqual(self.w.list(),[])
        with self.assertRaises(CursorExpired):self.log.read(0)
        self.assertEqual(self.s.state,"adapter_connected")
        self.assertEqual(self.s.boot_id,boot)
        # New event begins *after* clear, and no old pre-roll or pending PCM.
        self.s.audio.ingest(self.ch,2400,b"\x03\x00"*1600,True)
        self.s.audio.ingest(self.ch,4000,b"",False);self.writer.flush()
        rows=[decode(x) for _,x in self.log.read(floor)]
        self.assertEqual(rows[0][0]["monotonic_sample_index"],2400)
        self.assertEqual(rows[0][0]["preroll_samples"],0)
        self.assertEqual(b"".join(p for h,p in rows if h["type"]=="AUDIO"),b"\x03\x00"*1600)
        self.assertGreater(self.log.bounds()["latest"],floor)
    def test_confirmed_clear_generation_and_active_cut(self):
        self.accept("a"*64)
    def test_pressure_refuses_without_deleting(self):
        self.s.audio.ingest(self.ch,0,b"\x01\x00"*1600,True);self.writer.flush()
        old=self.log.archive_id;before=self.log.bounds()
        self.s._reader_health["dma_reader_queued"]=100
        out=[];t=threading.Thread(target=lambda:out.append(self.s.request_archive_clear()));t.start()
        for _ in range(1000):
            if self.s._clear_request:break
            time.sleep(.001)
        self.s._service_archive_clear(self.writer);t.join(3)
        self.assertEqual(out[0]["state"],"refused")
        self.assertEqual(self.log.archive_id,old)
        self.assertEqual(self.log.bounds(),before)
    def test_failed_busy_preserves_writer_pending_and_db(self):
        self.s.audio.ingest(self.ch,0,b"\x01\x00"*1600,True);self.writer.flush()
        self.s.audio.ingest(self.ch,1600,b"\x02\x00"*1600,True)
        before=self.log.bounds();old=self.log.archive_id;pending=list(self.writer.rows)
        with sqlite3.connect(self.log.path) as db:
            db.execute("BEGIN IMMEDIATE")
            with self.assertRaises(sqlite3.OperationalError):self.writer.clear_live()
        self.assertFalse(self.writer.failed);self.assertEqual(self.writer.rows,pending)
        self.assertEqual(self.log.archive_id,old);self.assertEqual(self.log.bounds(),before)
        self.writer.flush();self.assertGreater(self.log.bounds()["latest"],before["latest"])
    def test_full_archive_bounded_clear(self):
        for i in range(5100):
            self.writer.append(dict(frequency_hz=156800000,event_id="fill",type="AUDIO"),b"x"*3200)
        self.writer.flush()
        self.assertGreater(self.log.bounds()["used_bytes"],15900000)
        before=self.log.bounds()
        result=self.writer.clear_live()
        print("FULL-LIVE-CLEAR",result)
        self.assertEqual(self.log.bounds()["used_bytes"],0)
        self.assertEqual(result["floor"],before["latest"])
        self.assertEqual(result["state"],"cleared")
        self.writer.append(dict(frequency_hz=156800000,event_id="new",type="AUDIO"),b"new")
        self.writer.flush()
        self.assertGreater(self.log.bounds()["latest"],before["latest"])
    def test_private_authority(self):
        if not hasattr(__import__("os"),"O_NOFOLLOW"):self.skipTest("POSIX control directory")
        p=self.path/"token"; token=create_authority(p);self.assertEqual(read_authority(p),token)
        self.assertNotEqual(create_authority(p),token)
        p.unlink();p.symlink_to(self.path/"public")
        (self.path/"public").write_text("a"*64)
        with self.assertRaises(OSError):read_authority(p)
