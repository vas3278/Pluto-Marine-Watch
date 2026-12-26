import sys as _sys, unittest as _unittest
if _sys.platform != "linux":
    raise _unittest.SkipTest("Linux-only Pluto admin/SQLite gate")
import errno,http.client,io,json,tempfile,threading,unittest,time
from pathlib import Path
from unittest.mock import patch
from pmw.admin_service import Admin,run_command,handler as admin_handler
from pmw.recovery import Journal,eligible
from pmw.dma_page_reader_native import NativeDMAReadError
from pmw.receiver_service import ReceiverService
from pmw.receiver_log import ReceiverLog
from pmw.plan_builder import factory_request
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer
from http.server import ThreadingHTTPServer
import urllib.request,urllib.error

def fault(boot="old",cal=True,ais=True):
    return dict(radio="adapter_error",recovery_ready=True,recovery_reason="native_enobufs",
                dma_reader_backend="native",dma_backend="native",dma_reader_sticky_errno=105,
                dma_reader_queued=0,dma_reader_pages_read=476710,dma_reader_pages_delivered=476710,
                boot_id=boot,plan_id="p",squelch={"enabled":cal},ais_requested=ais)

class Fixture:
    def __init__(self):
        self.h=fault();self.commands=[];self.enter=threading.Event();self.release=threading.Event()
        self.block_start=False;self.external_stop=False;self.cap={"state":"error","gap":True}
        self.admin=Admin(self.run,lambda:self.h,interval=.01,recovery_path=None,stop_intent=lambda:self.external_stop)
        self.admin.capture_status=lambda:self.cap
    def run(self,a):
        self.commands.append(a)
        if a=="status":return (0,"PMW bench is stopped." if self.h is None else "process exists")
        if a=="validate":return 0,"valid"
        if a in ("stop","recovery_stop"):self.h=None;return 0,"stopped"
        if a.startswith("start") or a.startswith("recovery_start"):
            if self.block_start:self.enter.set();self.release.wait(3)
            self.h=dict(radio="adapter_connected",boot_id="new",plan_id="p",dma_backend="native",dma_reader_pages_read=20,
                        squelch={"enabled":"calibrated" in a},ais_requested="ais" in a,ais="waiting_signal")
            return 0,"started"
        raise AssertionError(a)
    def trigger(self):
        self.admin._consider_recovery(self.h,self.cap)
    def join(self):
        if self.admin.worker:self.admin.worker.join(4);assert not self.admin.worker.is_alive()

class RecoveryTests(unittest.TestCase):
    def test_exact_eligibility(self):
        self.assertTrue(eligible(fault(),{"state":"error"}))
        for key,val in (("dma_reader_sticky_errno",errno.EIO),("dma_reader_sticky_errno",errno.EMSGSIZE),
                        ("dma_reader_sticky_errno",errno.EPIPE),("recovery_ready",False),
                        ("recovery_reason","generic"),("dma_reader_queued",1),
                        ("dma_reader_pages_delivered",476709),("ais_requested",None)):
            h=fault();h[key]=val;self.assertFalse(eligible(h,None),(key,val))
        self.assertFalse(eligible(fault(),{"state":"recording"}))
        self.assertFalse(eligible(fault(cal=False,ais=True),None))
    def test_preserves_mode_and_capture_partial_no_rearm(self):
        f=Fixture();f.trigger();f.join()
        self.assertEqual(f.commands,["validate","recovery_stop","status","recovery_start_calibrated_ais"])
        self.assertEqual(f.admin.snapshot()["recovery"]["state"],"recovered")
        self.assertEqual(f.admin.snapshot()["recovery"]["accepted_pages"],476710)
        self.assertIsNone(f.admin.snapshot()["recovery"]["lost_samples"])
        self.assertEqual(f.cap,{"state":"error","gap":True})
        f.h=fault("new");f.trigger();f.join()
        self.assertEqual(f.admin.snapshot()["recovery"]["attempts"],1)
        self.assertEqual(f.admin.snapshot()["recovery"]["incidents"],2)
        self.assertEqual(f.admin.snapshot()["recovery"]["state"],"waiting")
    def test_manual_stop_during_start_wins(self):
        f=Fixture();f.block_start=True;f.trigger();self.assertTrue(f.enter.wait(2))
        self.assertFalse(f.admin.submit({"action":"calibrate","confirm_known_quiet":True}))
        self.assertTrue(f.admin.submit({"action":"stop"}));f.release.set();f.join()
        self.assertIsNone(f.h);self.assertEqual(f.commands[-2:],["stop","status"])
        self.assertEqual(f.admin.snapshot()["recovery"]["state"],"cancelled")
    def test_http_operator_stop_during_recovery(self):
        f=Fixture();f.block_start=True;f.trigger();self.assertTrue(f.enter.wait(2))
        server=BoundedHTTPServer(("127.0.0.1",0),admin_handler(f.admin),max_workers=4,quiet_requests=True)
        t=threading.Thread(target=server.serve_forever);t.start()
        host=f"127.0.0.1:{server.server_port}"
        def send(action):
            c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
            try:
                c.request("POST","/api/action",json.dumps({"action":action}),
                          {"Host":host,"Origin":"http://"+host,"X-PMW-Admin":"1","Content-Type":"application/json"})
                r=c.getresponse();r.read();return r.status
            finally:c.close()
        try:
            self.assertEqual(send("start"),409)
            self.assertEqual(send("stop"),202)
            f.release.set();f.join();self.assertIsNone(f.h)
            self.assertEqual(f.admin.snapshot()["recovery"]["state"],"cancelled")
        finally:
            f.release.set();server.shutdown();t.join();server.server_close()
    def test_external_manual_stop_during_start(self):
        f=Fixture();f.block_start=True;f.trigger();self.assertTrue(f.enter.wait(2))
        f.external_stop=True;f.release.set();f.join()
        self.assertIsNone(f.h);self.assertEqual(f.commands[-2:],["stop","status"])
        self.assertEqual(f.admin.snapshot()["recovery"]["state"],"cancelled")
        f.h=fault("other");f.trigger();self.assertEqual(f.admin.snapshot()["recovery"]["attempts"],1)
    def test_hardware_fault_no_retry(self):
        f=Fixture();f.h["dma_reader_sticky_errno"]=5;f.trigger()
        self.assertEqual(f.commands,[])
    def test_journal_delay_persist_and_no_lifetime_limit(self):
        now=[1.]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"recovery.json";j=Journal(p,lambda:now[0])
            self.assertTrue(j.consider(fault("a")));j.finish("recovered","ok")
            now[0]+=405
            h=fault("b");h["ingest_timing"]={"pages_processed":476710,"queue_history":[[i,0,1] for i in range(50)]}
            self.assertFalse(j.consider(h))
            self.assertEqual(j.snapshot()["retry_in_seconds"],195)
            j=Journal(p,lambda:now[0])
            self.assertEqual(j.snapshot()["history"][-1]["evidence"]["ingest_timing"]["pages_processed"],476710)
            self.assertEqual(len(j.snapshot()["history"][-1]["evidence"]["ingest_timing"]["queue_history"]),50)
            now[0]+=194;self.assertFalse(j.consider(h))
            now[0]+=1;self.assertTrue(j.consider(h));j.finish("recovered","ok")
            now[0]+=100
            self.assertFalse(j.consider(fault("c")))
            self.assertEqual(j.snapshot()["retry_in_seconds"],1100)
            now[0]+=1100;self.assertTrue(j.consider(fault("c")));j.finish("recovered","ok")
            for i in range(10):
                now[0]+=3601
                self.assertTrue(j.consider(fault(str(i))))
                j.finish("recovered","ok");j=Journal(p,lambda:now[0])
            self.assertEqual(j.snapshot()["attempts"],13)
            self.assertEqual(len(j.snapshot()["history"]),8)
            self.assertIsNone(j.snapshot()["lost_samples"])
    def test_waiting_manual_stop_and_changed_identity(self):
        f=Fixture();now=[1.];f.admin.recovery.clock=lambda:now[0]
        f.trigger();f.join();now[0]+=405
        f.h=fault("new");f.trigger()
        self.assertEqual(f.admin.snapshot()["recovery"]["state"],"waiting")
        self.assertTrue(f.admin.submit({"action":"stop"}));f.join()
        now[0]+=3601;f.h=fault("new");f.trigger()
        self.assertEqual(f.admin.snapshot()["recovery"]["state"],"cancelled")
        self.assertEqual(f.admin.snapshot()["recovery"]["attempts"],1)
    def test_completed_iq_clear_does_not_cancel_waiting(self):
        f=Fixture();now=[1.];f.admin.recovery.clock=lambda:now[0]
        f.trigger();f.join();now[0]+=405;f.h=fault("second");f.trigger()
        self.assertEqual(f.admin.snapshot()["recovery"]["retry_in_seconds"],195)
        with patch("pmw.admin_service.iq_capture.clear",side_effect=lambda:setattr(f,"cap",None)):
            self.assertTrue(f.admin.submit({"action":"capture_clear"}));f.join()
        self.assertEqual(f.admin.snapshot()["recovery"]["state"],"waiting")
        now[0]+=195;f.trigger();f.join()
        self.assertEqual(f.admin.snapshot()["recovery"]["state"],"recovered")
        self.assertEqual(f.admin.snapshot()["recovery"]["attempts"],2)
    def test_waiting_external_stop_and_interrupted(self):
        f=Fixture();now=[1.];f.admin.recovery.clock=lambda:now[0]
        f.trigger();f.join();now[0]+=405;f.h=fault("new");f.trigger()
        f.external_stop=True;f.trigger()
        self.assertEqual(f.admin.snapshot()["recovery"]["state"],"cancelled")
        f.external_stop=False;now[0]+=3601;f.trigger()
        self.assertEqual(f.admin.snapshot()["recovery"]["attempts"],1)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"recovery.json";j=Journal(p,lambda:now[0])
            self.assertTrue(j.consider(fault("a")))
            j=Journal(p,lambda:now[0]);self.assertFalse(j.consider(fault("b")))
            self.assertEqual(j.snapshot()["state"],"blocked")
    def test_uncertain_stop_no_restart(self):
        f=Fixture();run=f.run
        def fail(a):
            if a=="recovery_stop":f.commands.append(a);return 1,"cannot stop"
            return run(a)
        f.admin.run=fail;f.trigger();f.join()
        self.assertEqual(f.commands,["validate","recovery_stop"])
        self.assertEqual(f.admin.snapshot()["recovery"]["state"],"error")
    def test_ais_env_contract(self):
        with patch("pmw.admin_service._run_fixed",return_value=(0,"ok")) as r:
            run_command("start_calibrated_ais")
            self.assertEqual(r.call_args.args[1]["PMW_AIS_DECODE"],"1")
            self.assertNotIn("PMW_AIS_CAPTURE_SECONDS",r.call_args.args[1])
            run_command("capture_180_calibrated_ais")
            self.assertEqual(r.call_args.args[1]["PMW_AIS_CAPTURE_SECONDS"],"180")
            run_command("recovery_start_calibrated_ais")
            self.assertEqual(r.call_args.args[1]["PMW_RECOVERY_INTERNAL"],"1")
            self.assertNotIn("PMW_AIS_CAPTURE_SECONDS",r.call_args.args[1])
            run_command("start")
            self.assertNotIn("PMW_RECOVERY_INTERNAL",r.call_args.args[1])
            self.assertNotIn("PMW_AIS_DECODE",r.call_args.args[1])

class FinalizationTests(unittest.TestCase):
    def run_fault(self,error,close_fails=False,capture=None):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"archive",16000000)
            svc=ReceiverService(log,factory_request(standard_capacity=30),standard_capacity=30,native_dma_path=None)
            svc.capture=capture
            svc._prepared_native=object();svc._prepared_dma_reader=object()
            stream=io.BytesIO()
            class Reader:
                def __init__(self,*args):self.handle=object()
                def close(self):
                    if close_fails:raise OSError("close timeout")
                    self.handle=None
                    svc._publish_dma_reader(dict(dma_reader_backend="native",dma_reader_sticky_errno=105,
                        dma_reader_queued=0,dma_reader_pages_read=476710,dma_reader_pages_delivered=476710))
            def consume(*args):raise error
            svc._consume_native_pages=consume
            with patch("pmw.receiver_service.NativePageStream",Reader):
                with self.assertRaises(OSError):svc.consume(stream,"dma_pages")
            self.assertFalse(svc.snapshot()["recovery_ready"])
            svc.close_prepared_ingest();svc.confirm_recovery_ready(True)
            return svc.snapshot()
    def test_native_clean_only(self):
        h=self.run_fault(NativeDMAReadError(105,476710))
        self.assertTrue(h["recovery_ready"]);self.assertEqual(h["recovery_reason"],"native_enobufs")
        self.assertFalse(self.run_fault(OSError(105,"archive fault"))["recovery_ready"])
        self.assertFalse(self.run_fault(NativeDMAReadError(5,476710))["recovery_ready"])
        self.assertFalse(self.run_fault(NativeDMAReadError(105,476710),True)["recovery_ready"])
    def test_capture_terminal_required(self):
        class Capture:terminal=True
        with patch("pmw.iq_capture.read_status",return_value={"state":"recording"}):
            self.assertFalse(self.run_fault(NativeDMAReadError(105,476710),capture=Capture())["recovery_ready"])
        with patch("pmw.iq_capture.read_status",return_value={"state":"error"}):
            self.assertTrue(self.run_fault(NativeDMAReadError(105,476710),capture=Capture())["recovery_ready"])

class PressureTests(unittest.TestCase):
    def test_classic_machine_guard_health_survives(self):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"archive",16000000)
            h=dict(radio="adapter_connected",dma_reader_backend="native",dma_reader_queued=64,dma_reader_stats_age_ms=1)
            for machine in (False,True):
                server=ThreadingHTTPServer(("127.0.0.1",0),handler(log,status_provider=lambda:h,receiver_priority=True,machine_only=machine))
                t=threading.Thread(target=server.serve_forever);t.start()
                try:
                    base=f"http://127.0.0.1:{server.server_port}/api/v1/"
                    with urllib.request.urlopen(base+"health",timeout=3) as r:self.assertEqual(r.status,200)
                    for endpoint in (["log","stream"] if machine else ["events","events/x/audio.wav","channels","channel-log","log"]):
                        with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(base+endpoint,timeout=3)
                        self.assertEqual(err.exception.code,503,endpoint)
                finally:server.shutdown();t.join();server.server_close()

    def test_machine_stream_closes_under_pressure(self):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"archive",16000000)
            h=dict(radio="adapter_connected",dma_reader_backend="native",dma_reader_queued=0,dma_reader_stats_age_ms=1)
            server=ThreadingHTTPServer(("127.0.0.1",0),handler(log,status_provider=lambda:h,receiver_priority=True,machine_only=True,tail_seconds=10))
            t=threading.Thread(target=server.serve_forever);t.start()
            c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
            try:
                c.request("GET","/api/v1/stream?after=0")
                r=c.getresponse();self.assertEqual(r.status,200)
                h["dma_reader_queued"]=64
                self.assertEqual(r.read(),b"") # EOF, no fabricated archive frames/cursors.
            finally:c.close();server.shutdown();t.join();server.server_close()
