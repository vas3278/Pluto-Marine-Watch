"""ARM route-mask integration on the native ingest callback/page contract."""
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer
from pmw.receiver_service import ReceiverService
from pmw.receiver_log import ReceiverLog
from pmw.plan_builder import factory_request
from protocol.framing import decode
from pmw.audio_archive import inspect_event
from test_fm_squelch import tone

class ProcessingMask(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.log=ReceiverLog(Path(self.temp.name)/"ring",16000000)
        lib=os.getenv("PMW_TEST_FM_SQL_LIB")
        self.s=ReceiverService(self.log,factory_request(standard_capacity=30),standard_capacity=30,
                               fm_squelch=bool(lib),fm_sql_library=lib,native_dma_path=None)
        self.s.state="adapter_connected";self.s.dma_backend="native"
        self.ch,self.other=list(self.s.audio.frequencies)[:2]
        self.f=self.s.routes[self.ch]["frequency_hz"]
        self.writer=self.log.ingest_writer();self.addCleanup(self.writer.close)
        self.s.audio.log=self.writer

    def change(self,ch,enabled):
        f=self.s.routes[ch]["frequency_hz"];s=self.s.processing()
        return dict(frequency_hz=f,enabled=enabled,plan_id=s["plan_id"],boot_id=s["boot_id"])

    def request(self,ch,enabled,boundary):
        out=[];t=threading.Thread(target=lambda:out.append(self.s.processing(self.change(ch,enabled))))
        t.start()
        for _ in range(500):
            if self.s._route_request is not None:break
            time.sleep(.001)
        self.assertIsNotNone(self.s._route_request)
        boundary();t.join(3);self.assertFalse(t.is_alive());self.assertEqual(len(out),1)
        return out[0]

    def test_native_callback_route_mask_and_archive(self):
        class Capture:
            def __init__(self):self.stopped=[]
            def stop_route(self,ch):self.stopped.append(ch)
        class AIS:
            def __init__(self):self.switches=[]
            def can_switch(self,ch):return True
            def set_enabled(self,ch,enabled):self.switches.append((ch,enabled))
            error=None
        self.s.capture=Capture();self.s.ais=AIS()
        digital=next(i for i,r in enumerate(self.s.routes) if r["kind"]=="digital")
        boot=self.s.boot_id;archive=self.log.archive_id
        def native(_,pages,config,pcm,iq,metric,**kw):
            boundary=kw["on_page_end"];payload=tone(.04)
            n=kw["chunk_samples"]
            def feed(k):
                for ch in (self.ch,self.other):
                    for j in range(0,n,160):metric(ch,((k*n+j+160)*25//8-1)*256,100,10,16)
                    pcm(ch,k*n,payload[:2*n],True)
                iq(32);boundary()
            # Make both channels active; exercise real native FM SQL companion if configured.
            for k in range(10):feed(k)
            self.assertIsNotNone(self.s.audio.states[self.ch].event_id)
            self.request(self.ch,False,boundary)
            self.assertIsNone(self.s.audio.states[self.ch].event_id)
            self.assertEqual(self.s.audio.states[self.ch].history_samples,0)
            for k in range(10,20):feed(k)
            self.assertEqual(self.s.audio.states[self.ch].history_samples,0)
            if self.s.bench_gate:self.assertIsNone(self.s.bench_gate.streams[self.ch].next_index)
            self.assertIsNotNone(self.s.audio.states[self.other].event_id)
            self.request(digital,False,boundary)
            self.assertEqual(self.s.capture.stopped,[digital])
            self.request(self.ch,True,boundary)
            feed(20) # discard native callback that could cross disable boundary
            self.assertEqual(self.s.audio.states[self.ch].history_samples,0)
            for k in range(21,31):feed(k)
            self.assertIsNotNone(self.s.audio.states[self.ch].event_id)
            self.assertIn((digital,False),self.s.ais.switches)
            return True
        with patch("pmw.receiver_service.DMAPageReader"):
            self.assertTrue(self.s._consume_native_pages(native,None,None,self.writer))
        self.s.audio.close();self.writer.flush()
        self.assertEqual(self.s.boot_id,boot);self.assertEqual(self.log.archive_id,archive)
        self.assertEqual(self.s.iq_samples,31*32) # transport count unaffected
        rows=[decode(x) for _,x in self.log.read(0,limit=1000)]
        ids={h["event_id"] for h,p in rows if h["frequency_hz"]==self.f}
        summaries=[inspect_event([(h,p) for h,p in rows if h["event_id"]==eid])[0] for eid in ids]
        self.assertEqual(len(summaries),2)
        self.assertEqual({h["reason"] for h in summaries},{"operator_disabled","shutdown"})
        self.assertTrue(all(h["status"]=="complete" for h in summaries))
        self.assertEqual(sum(h["type"]=="EVENT_START" for h,p in rows if h["frequency_hz"]==self.s.routes[self.other]["frequency_hz"]),1)

    def test_toggle_cannot_bypass_startup_mute(self):
        audio=self.s.audio;audio.startup_mute_samples=32000
        audio.ingest(self.ch,0,b"\x10\x00"*640,True)
        self.assertTrue(audio.startup_closed(self.ch));audio.reset_route(self.ch)
        self.assertTrue(audio.startup_closed(self.ch));self.assertEqual(audio.states[self.ch].startup_until,32000)
        audio.ingest(self.ch,1280,b"\x10\x00"*640,True)
        self.assertIsNone(audio.states[self.ch].event_id)
        audio.ingest(self.ch,32000,b"\x10\x00"*640,True)
        self.assertFalse(audio.startup_closed(self.ch));self.assertIsNotNone(audio.states[self.ch].event_id)

    def test_secure_http_and_selected_live_disabled(self):
        server=BoundedHTTPServer(("127.0.0.1",0),handler(self.log,receiver_config=self.s.config,
              live=self.s.live,continuous_live=True,processing_provider=self.s.processing,status_provider=self.s.snapshot))
        worker=threading.Thread(target=server.serve_forever);worker.start()
        self.addCleanup(server.server_close);self.addCleanup(worker.join);self.addCleanup(server.shutdown)
        def request(method,path,body=None,headers=None):
            c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
            try:
                c.request(method,path,body,headers or {})
                r=c.getresponse();return r.status,json.loads(r.read())
            finally:c.close()
        h={"Content-Type":"application/json","X-PMW-Settings":"1","Origin":f"http://127.0.0.1:{server.server_port}"}
        body=json.dumps(self.change(self.ch,False))
        self.assertEqual(request("POST","/api/v1/processing",body,{})[0],403)
        self.assertEqual(request("POST","/api/v1/processing",json.dumps(dict(self.change(self.ch,False),boot_id="old")),h)[0],400)
        out=[];t=threading.Thread(target=lambda:out.append(request("POST","/api/v1/processing",body,h)));t.start()
        for _ in range(500):
            if self.s._route_request is not None:break
            time.sleep(.001)
        self.assertIsNotNone(self.s._route_request);self.s._service_route_mask();t.join(3)
        self.assertEqual(out[0][0],200);self.assertEqual(out[0][1]["disabled_hz"],[self.f])
        self.assertEqual(request("GET",f"/api/v1/listen?frequency_hz={self.f}&realtime=1&monitor=raw")[0],409)
        self.assertEqual(request("GET","/api/v1/processing")[1]["disabled_hz"],[self.f])

if __name__=="__main__":unittest.main()
