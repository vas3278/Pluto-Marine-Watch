import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from pmw.receiver_http import handler
from pmw.receiver_log import ReceiverLog
from protocol.framing import read_frame, encode

class ReceiverHTTPTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.log=ReceiverLog(Path(self.temp.name)/"receiver.sqlite",2000)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),handler(self.log,tail_seconds=1))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.base="http://127.0.0.1:"+str(self.server.server_address[1])
    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()
    def append(self,k):
        return self.log.append(dict(event_id=str(k),frequency_hz=156800000,type="AUDIO"),b"x"*100)
    def test_replay_and_live(self):
        self.append(1)
        self.append(2)
        with urlopen(self.base+"/api/v1/log?after=0&limit=1",timeout=3) as r:
            self.assertEqual(r.headers["X-PMW-Next-Cursor"],"1")
            self.assertEqual(read_frame(r)[0]["cursor"],1)
            self.assertIsNone(read_frame(r))
        with urlopen(self.base+"/api/v1/stream?after=1",timeout=3) as r:
            self.assertEqual(read_frame(r)[0]["cursor"],2)
            self.append(3)
            self.assertEqual(read_frame(r)[0]["cursor"],3)
    def test_expired_and_invalid(self):
        for k in range(30):
            self.append(k)
        for url,status in [("/api/v1/log?after=0",410),("/api/v1/stream?after=0",410),
                           ("/api/v1/log?after=999",409),("/api/v1/log?after=x",400),
                           ("/api/v1/log?limit=0",400)]:
            with self.assertRaises(HTTPError) as ctx:
                urlopen(self.base+url,timeout=3)
            self.assertEqual(ctx.exception.code,status)
            ctx.exception.close()
    def get_json(self,url):
        with urlopen(self.base+url,timeout=3) as reply:
            return json.load(reply)

    def preview(self,data):
        req=Request(self.base+"/api/v1/plans/validate",
                    data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})
        with urlopen(req,timeout=3) as reply:
            return json.load(reply)

    def test_catalog_distinct_from_current_and_preview(self):
        catalog=self.get_json("/api/v1/plans/catalog")
        current=self.get_json("/api/v1/plans/current")
        self.assertEqual((len(catalog["channels"]),len(current["configured_routes"])),(93,36))
        self.assertEqual(catalog["standard_limit"],36)
        self.assertFalse(current["input_configured"])
        self.assertFalse(current["hardware_approved"])
        self.assertEqual([x["route_id"] for x in current["configured_routes"]],list(range(36)))
        self.assertEqual({x["frequency_hz"]:x["priority"] for x in current["configured_routes"]},
                         {x["frequency_hz"]:x["factory_priority"] for x in catalog["channels"]
                          if x["factory_priority"] is not None})
        self.assertEqual(len(self.get_json("/api/v1/desktop/channels")),36)
        self.assertEqual(self.get_json("/api/v1/channels")["channel_limit"],36)
        staged=self.preview(dict(lo_hz=433025000,channels=[
            dict(channel="DIG",frequency_hz=433000000,mode="IQ"),
            dict(channel="VOICE",frequency_hz=433050000,mode="NFM")]))
        route=staged["preview"]["routes"]
        self.assertEqual([(x["fft_bin"],x["route_id"],x["priority"]) for x in route],[(1,0,2),(511,1,1)])
        self.assertEqual([x["channel"] for x in staged["draft_request"]["channels"]],["DIG","VOICE"])
        self.assertFalse(staged["active_changed"])
        self.assertTrue(staged["restart_required"])
        self.assertFalse(staged["preview"]["activation_ready"])
        self.assertEqual(self.preview(staged["draft_request"]),staged)
        self.assertEqual(self.get_json("/api/v1/plans/current"),current)

    def test_rejects_bad_preview(self):
        a=dict(frequency_hz=433000000,mode="NFM")
        wrong=[
            (dict(grids=[dict(start_hz=433000000,step_hz=25000,count=37)]),400),
            (dict(channels=[a,a]),400),
            (dict(channels=[a,dict(a,frequency_hz=433012500)]),400),
            (dict(channels=[dict(a,mode="unknown")]),400),
            (dict(channels=[dict(a,route_id=3)]),400),
            (dict(channels=[dict(a,frequency_hz=156800000)]),400),
            (dict(channels=[dict(a,channel="x"*17000)]),413),
        ]
        for body,status in wrong:
            with self.subTest(status=status),self.assertRaises(HTTPError) as ctx:
                self.preview(body)
            self.assertEqual(ctx.exception.code,status)
            ctx.exception.close()
        approved=self.preview({"allow_extended_tuning":True,"channels":[dict(a,frequency_hz=156800000)]})
        self.assertTrue(approved["requires_extended_tuning_opt_in"])
        self.assertFalse(approved["preview"]["hardware_approved"])
        self.assertNotIn("allow_extended_tuning",approved["draft_request"])

    def test_machine_port_blocks_plan_routes(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.server=ThreadingHTTPServer(("127.0.0.1",0),handler(self.log,machine_only=True))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.base="http://127.0.0.1:"+str(self.server.server_address[1])
        for path in ("/api/v1/plans/current","/api/v1/plans/catalog"):
            with self.assertRaises(HTTPError) as ctx:
                self.get_json(path)
            self.assertEqual(ctx.exception.code,404)
            ctx.exception.close()
        with self.assertRaises(HTTPError) as ctx:
            self.preview(dict(channels=[dict(frequency_hz=433000000,mode="NFM")]))
        self.assertEqual(ctx.exception.code,404)
        ctx.exception.close()

    def test_embedded_planner_assets(self):
        for path,expected in (("/",b'id="planOpen"'),("/classic",b'id="plan-editor"'),
                              ("/plan_editor.js",b'/api/v1/plans/validate')):
            with urlopen(self.base+path,timeout=3) as response:
                self.assertIn(expected,response.read())

    def test_framing_truncation(self):
        frame=encode({"cursor":1},b"abc")
        self.assertEqual(read_frame(io.BytesIO(frame))[1],b"abc")
        self.assertIsNone(read_frame(io.BytesIO(b"")))
        for n in range(1,len(frame)):
            with self.assertRaises(ValueError):
                read_frame(io.BytesIO(frame[:n]))

if __name__=="__main__":
    unittest.main()
