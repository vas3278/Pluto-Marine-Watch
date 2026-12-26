import sys as _sys, unittest as _unittest
if _sys.platform != "linux":
    raise _unittest.SkipTest("Linux-only Pluto admin/SQLite gate")
import http.client,io,json,os,tempfile,threading,time,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
from pmw.admin_service import Admin,handler
from pmw.http_admission import BoundedHTTPServer
from pmw import iq_capture

class IQZipTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.data=(b'\x11\x12\x00\x23\x24\xff'*20000)
        (self.root/'IQ1.iq24').write_bytes(self.data)
        self.cap=dict(state='complete',expected_samples=len(self.data)//6,
                      channels=[dict(file='IQ1.iq24',samples=len(self.data)//6,bytes=len(self.data))])
        self.meta=json.dumps(self.cap).encode()
        (self.root/'capture.json').write_bytes(self.meta)
        self.health=dict(radio='adapter_connected',dma_reader_queued=0,dma_reader_stats_age_ms=0)
        self.admin=Admin(lambda _: (0,'is stopped'),lambda:self.health,recovery_path=None)
        self.admin.capture_status=lambda:self.cap
        self.admin.sample=dict(process_state='stopped')
        self.admin.sample_at=time.monotonic()
        self.patches=[patch.object(iq_capture,'ROOT',self.root),
                      patch.object(iq_capture,'open_fixed',lambda root,name,flags:os.open(root/name,flags))]
        for p in self.patches:p.start()
        self.server=BoundedHTTPServer(('127.0.0.1',0),handler(self.admin),max_workers=4,quiet_requests=True)
        self.thread=threading.Thread(target=self.server.serve_forever);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.thread.join();self.server.server_close()
        for p in self.patches:p.stop()
        self.tmp.cleanup()
    def get(self,path='/api/iq/capture.zip'):
        c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        try:
            c.request('GET',path);r=c.getresponse()
            return r.status,dict(r.getheaders()),r.read()
        finally:c.close()
    def check_zip(self,b,method):
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read('IQ1.iq24'),self.data)
            self.assertEqual(z.read('capture.json'),self.meta)
            self.assertEqual(z.getinfo('IQ1.iq24').compress_type,method)
    def test_active(self):
        code,h,b=self.get();self.assertEqual(code,200)
        self.assertEqual(h['Transfer-Encoding'],'chunked')
        self.check_zip(b,zipfile.ZIP_DEFLATED);self.assertLess(len(b),len(self.data)//10)
    def test_stopped(self):
        self.health=None
        code,h,b=self.get();self.assertEqual(code,200);self.check_zip(b,zipfile.ZIP_DEFLATED)
    def test_external_start_before_health(self):
        from pmw.admin_service import ZipDownloadBudget
        self.health=None
        states=iter(["stopped","unknown"])
        self.admin.controller=lambda:next(states)
        budget=ZipDownloadBudget(self.admin,True)
        budget.check();self.assertTrue(budget.stopped)
        budget.next_probe=0  # next periodic check, stale cached stop, no health yet
        with self.assertRaisesRegex(OSError,"stopped state unverified"):
            budget.check()
    def test_stored(self):
        code,h,b=self.get('/api/iq/capture-stored.zip');self.assertEqual(code,200)
        self.assertEqual(int(h['Content-Length']),len(b));self.check_zip(b,zipfile.ZIP_STORED)
    def test_pressure_refusal(self):
        self.health['dma_reader_queued']=32
        self.assertEqual(self.get()[0],409)
        self.health['dma_reader_queued']=0
        self.assertEqual(self.get()[0],200)
    def test_truncated_refusal(self):
        (self.root/'IQ1.iq24').write_bytes(b'bad')
        self.assertEqual(self.get()[0],409)
    def test_pressure_midstream(self):
        # Force the second check to observe pressure with the actual HTTP entrypoint.
        from pmw.admin_service import ZipDownloadBudget
        original=ZipDownloadBudget.check
        def check(budget):
            budget.next_probe=0
            if budget.bytes_sent>0:self.health['dma_reader_queued']=32
            return original(budget)
        with patch.object(ZipDownloadBudget,'check',check):
            with self.assertRaises(http.client.IncompleteRead):self.get()
        self.health['dma_reader_queued']=0
        self.assertEqual(self.get()[0],200)
if __name__=='__main__':unittest.main()
