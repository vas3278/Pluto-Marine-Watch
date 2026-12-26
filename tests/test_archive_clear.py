import sys as _sys, unittest as _unittest
if _sys.platform != "linux":
    raise _unittest.SkipTest("Linux-only Pluto admin/SQLite gate")
import fcntl,http.client,json,os,sqlite3,tempfile,threading,time,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from pmw.archive_clear import _clear_with_lock,_private_directory
from pmw.receiver_log import ReceiverLog,CursorExpired
from pmw.receiver_http import handler as receiver_handler
from pmw.admin_service import Admin,handler as admin_handler
from pmw.http_admission import BoundedHTTPServer

class ArchiveFixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.db=self.root/"ring.sqlite";self.lock=self.root/"receiver.lock"
        self.lock.write_bytes(b"controller-owned")
        self.log=ReceiverLog(self.db,1024*1024)
        self.first=self.log.append(dict(type="EVENT_START",frequency_hz=156800000,event_id="old-epoch"))
        self.latest=self.log.append(dict(type="EVENT_END",frequency_hz=156800000,event_id="old-epoch"))
        self.protected={name:self.root/name for name in ("IQ1.iq24","quiet-floors.json","sql.json","capture.json")}
        for name,path in self.protected.items():path.write_bytes(name.encode())
        self.before=self.log.archive_id
    def clear(self):return _clear_with_lock(self.db,self.lock,_private_directory)
    def assert_preserved(self):
        for name,path in self.protected.items():self.assertEqual(path.read_bytes(),name.encode())
        self.assertEqual(self.lock.read_bytes(),b"controller-owned")
    def test_clear_generation_monotonic_and_new_append(self):
        result=self.clear();self.assertEqual(result["cleared_records"],2)
        self.assertEqual(result["floor"],self.latest);self.assertNotEqual(result["archive_id"],self.before)
        new=ReceiverLog(self.db,1024*1024)
        self.assertEqual(new.archive_id,result["archive_id"])
        self.assertEqual(new.bounds()["used_bytes"],0);self.assertEqual(new.bounds()["floor"],self.latest)
        self.assertEqual(new.cached_bounds()[0]["latest"],self.latest)
        self.assertEqual(new.event_starts(self.latest),([],self.latest))
        with self.assertRaises(CursorExpired):new.event_starts(self.first)
        self.assertEqual(new.recent_event_ids(),[])
        self.assertEqual(new.channel_activity(),{})
        self.assertEqual(new.event_records("old-epoch"),[])
        w=new.ingest_writer()
        w.append(dict(type="EVENT_START",frequency_hz=156800000,event_id="new-epoch"))
        w.flush();w.close()
        self.assertEqual(new.bounds()["latest"],self.latest+1)
        self.assertEqual(new.event_starts(self.latest)[0],[(self.latest+1,"new-epoch",156800000)])
        self.assert_preserved()
    def test_receiver_lock_busy_rejects(self):
        with self.lock.open("rb+") as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaisesRegex(OSError,"lock busy"):self.clear()
        self.assertEqual(self.log.bounds()["latest"],self.latest)
        self.assertEqual(ReceiverLog(self.db,1024*1024).archive_id,self.before)
        self.assert_preserved()
    def test_sql_writer_and_reader_reject(self):
        for op in ("BEGIN IMMEDIATE","BEGIN"):
            with sqlite3.connect(self.db) as db:
                db.execute(op);db.execute("SELECT * FROM receiver_log").fetchall()
                with self.assertRaises(OSError):self.clear()
                db.rollback()
        self.assertEqual(ReceiverLog(self.db,1024*1024).archive_id,self.before)
        self.assertEqual(len(self.log.event_records("old-epoch")),2)
    def test_symlink_sidecar_and_mount_refusal(self):
        target=self.root/"IQ1.iq24";bad=Path(str(self.db)+"-journal")
        bad.symlink_to(target)
        with self.assertRaisesRegex(OSError,"unsafe"):self.clear()
        bad.unlink()
        with self.assertRaises(OSError):_clear_with_lock(self.db,self.lock,lambda _: (_ for _ in ()).throw(OSError("not tmpfs")))
        self.assert_preserved()
    def test_absent_db_no_creation_and_orphan_refusal(self):
        missing=self.root/"empty"/"ring.sqlite"
        missing.parent.mkdir(mode=0o700)
        ret=_clear_with_lock(missing,self.lock,_private_directory)
        self.assertTrue(ret["already_empty"]);self.assertFalse(missing.exists())
        Path(str(missing)+"-wal").write_bytes(b"orphan")
        with self.assertRaisesRegex(OSError,"orphaned"):_clear_with_lock(missing,self.lock,_private_directory)
        self.assertFalse(missing.exists())
    def test_unexpected_schema_rollback(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TABLE unrelated (v)");db.commit()
        with self.assertRaisesRegex(OSError,"unexpected archive schema"):self.clear()
        self.assertEqual(len(self.log.event_records("old-epoch")),2)
        self.assert_preserved()
    def test_archive_aware_client_requires_new_generation(self):
        self.clear();new=ReceiverLog(self.db,1024*1024)
        server=BoundedHTTPServer(("127.0.0.1",0),receiver_handler(new),quiet_requests=True)
        t=threading.Thread(target=server.serve_forever);t.start()
        try:
            def get(url):
                c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                try:c.request("GET",url);r=c.getresponse();return r.status,r.read()
                finally:c.close()
            status,data=get("/api/v1/log?after="+str(self.latest)+"&archive_id="+self.before)
            self.assertEqual(status,409);self.assertIn(b"archive_changed",data)
            self.assertEqual(get("/api/v1/log?after="+str(self.latest)+"&archive_id="+new.archive_id),(200,b""))
        finally:server.shutdown();t.join();server.server_close()
    def test_admin_http_confirmation_and_fresh_stop(self):
        process=["stopped"];health=[None]
        def run(action):
            self.assertEqual(action,"status")
            return (0,"PMW bench is stopped." if process[0]=="stopped" else "process exists") if process[0]!="unknown" else (1,"unknown")
        a=Admin(run,lambda:health[0],recovery_path=None,stop_intent=lambda:False)
        a.capture_status=lambda:{"state":"complete"} # IQ exists and is independent
        a.sample={"process_state":"stopped"};a.sample_at=time.monotonic()
        server=BoundedHTTPServer(("127.0.0.1",0),admin_handler(a),quiet_requests=True)
        t=threading.Thread(target=server.serve_forever);t.start()
        host=f"127.0.0.1:{server.server_port}"
        def send(body,origin=None):
            c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
            try:
                c.request("POST","/api/action",json.dumps(body),{"Origin":origin or "http://"+host,"Host":host,"X-PMW-Admin":"1","Content-Type":"application/json"})
                r=c.getresponse();r.read();return r.status
            finally:c.close()
        valid={"action":"archive_clear","confirm_clear_archive":True}
        try:
            with patch("pmw.admin_service.clear_stopped_archive",self.clear):
                self.assertEqual(send({"action":"archive_clear"}),400)
                self.assertEqual(send({"action":"archive_clear","confirm_clear_archive":1}),400)
                self.assertEqual(send(dict(valid,path="/etc/passwd")),400)
                self.assertEqual(send(valid,"http://evil.example"),403)
                a.sample={"process_state":"running"};self.assertEqual(send(valid),409)
                a.sample={"process_state":"stopped"}
                a.sample_at=time.monotonic()-13;self.assertEqual(send(valid),409);a.sample_at=time.monotonic()
                for state in ("unknown","running"):
                    process[0]=state
                    self.assertEqual(send(valid),202);a.worker.join(3)
                    self.assertEqual(a.snapshot()["action"]["state"],"error")
                    self.assertEqual(ReceiverLog(self.db,1024*1024).archive_id,self.before)
                process[0]="stopped";health[0]={"radio":"adapter_connected"}
                self.assertEqual(send(valid),202);a.worker.join(3)
                self.assertEqual(a.snapshot()["action"]["state"],"error")
                health[0]=None
                self.assertEqual(send(valid),202);a.worker.join(3)
                self.assertEqual(a.snapshot()["action"]["state"],"success")
                self.assertNotEqual(ReceiverLog(self.db,1024*1024).archive_id,self.before)
                self.assert_preserved()
        finally:server.shutdown();t.join();server.server_close()
