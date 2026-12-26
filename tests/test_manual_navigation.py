import sys as _sys, unittest as _unittest
if _sys.platform != "linux":
    raise _unittest.SkipTest("Linux-only Pluto admin/SQLite gate")
import http.client,json,os,tempfile,threading,unittest
from pathlib import Path
from pmw.admin_service import Admin,handler as admin_handler
from pmw.receiver_http import handler as receiver_handler
from pmw.http_admission import BoundedHTTPServer
from pmw.receiver_log import ReceiverLog
from pmw.manual_navigation import ManualNavigation,fix,position

class ManualNavigationTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.path=self.root/"manual-navigation.json"
        self.store=ManualNavigation(self.path)
        self.reader=ManualNavigation(self.path)
    def server(self,handler):
        srv=BoundedHTTPServer(("127.0.0.1",0),handler,quiet_requests=True)
        t=threading.Thread(target=srv.serve_forever);t.start()
        self.addCleanup(srv.server_close);self.addCleanup(t.join);self.addCleanup(srv.shutdown)
        return srv
    def req(self,srv,path,value=None,headers=None):
        host=f"127.0.0.1:{srv.server_port}"
        c=http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=3)
        method="GET" if value is None else "POST"
        h={"Host":host,"Origin":"http://"+host,"X-PMW-Admin":"1","Content-Type":"application/json"}
        h.update(headers or {})
        try:
            c.request(method,path,None if value is None else json.dumps(value),h)
            r=c.getresponse();return r.status,json.loads(r.read())
        finally:c.close()
    def test_http_security_and_restart(self):
        def forbidden(*args):raise AssertionError("manual position invoked receiver controller")
        admin=Admin(run=forbidden,health=forbidden,recovery_path=None,manual_navigation=self.store)
        a=self.server(admin_handler(admin))
        log=ReceiverLog(self.root/"ring",100000)
        ui=self.server(receiver_handler(log,manual_navigation=self.reader))
        machine=self.server(receiver_handler(log,machine_only=True,manual_navigation=ManualNavigation(self.path)))
        def get(s,path):return self.req(s,path)[1]
        def post(data,headers=None):return self.req(a,"/api/action",data,headers)[0]
        self.assertFalse(get(ui,"/api/v1/navigation")["valid"])
        payload=dict(action="navigation_set",lat=0,lon=-180)
        for headers in ({"Origin":"http://evil"},{"Host":"evil"},{"X-PMW-Admin":"0"}):
            self.assertEqual(post(payload,headers),403)
        for lat,lon in ((91,1),(-91,1),(1,181),(1,-181),(float("nan"),1),
                        (1,float("inf")),(True,1),("0",1),(None,1)):
            self.assertEqual(post(dict(action="navigation_set",lat=lat,lon=lon)),400)
        self.assertEqual(post(dict(payload,path="/tmp/other")),400)
        self.assertEqual(post(payload),202)
        self.assertEqual(self.path.stat().st_mode&0o777,0o600)
        expected=get(ui,"/api/v1/navigation")
        self.assertEqual(expected["position"],{"lat":0.0,"lon":-180.0})
        self.assertEqual(expected["source"],"manual");self.assertFalse(expected["position_fresh"])
        self.assertTrue(expected["valid"]);self.assertTrue(expected["position_valid"])
        for k in ("magnetic_heading","true_heading","cog","sog"):self.assertIsNone(expected[k])
        for k in ("heading_fresh","true_heading_fresh","cog_fresh","sog_fresh"):self.assertFalse(expected[k])
        health=get(machine,"/api/v1/health");self.assertEqual(health["navigation"],"not_connected")
        self.assertEqual(health["navigation_fix"],expected)
        self.assertEqual(get(ui,"/api/v1/desktop/health")["receiver"]["navigation_fix"],expected)
        self.assertEqual(get(a,"/api/status")["manual_navigation"],expected)
        # New provider instance after receiver stop/restart reads same RAM.
        self.assertEqual(ManualNavigation(self.path).snapshot(),expected)
        self.assertEqual(post(dict(action="navigation_set",lat=90,lon=180)),202)
        self.assertEqual(get(ui,"/api/v1/navigation")["position"],{"lat":90.0,"lon":180.0})
        self.assertEqual(post(dict(action="navigation_clear")),202)
        self.assertFalse(get(ui,"/api/v1/navigation")["valid"])
        self.assertFalse(ManualNavigation(self.path).snapshot()["valid"])
        self.assertIsNone(admin.action)
    def test_atomic_and_unsafe(self):
        self.store.write(position(-90,-180));self.assertTrue(self.reader.snapshot()["valid"])
        self.path.write_text("invalid")
        self.assertFalse(self.reader.snapshot()["valid"])
        self.store.write(position(0,0));self.assertEqual(self.reader.snapshot()["position"],{"lat":0.0,"lon":0.0})
        self.path.unlink();target=self.root/"target";target.write_text("untouched")
        self.path.symlink_to(target)
        self.assertFalse(self.reader.snapshot()["valid"])
        with self.assertRaises(OSError):self.store.write(None)
        self.assertEqual(target.read_text(),"untouched")
        self.path.unlink();self.path.mkdir()
        self.assertFalse(self.reader.snapshot()["valid"])
        with self.assertRaises(OSError):self.store.write(None)
    def test_live_override_and_stale_fallback(self):
        self.store.write(position(60,29))
        live=dict(source="nmea",valid=True,position_fresh=True,position={"lat":0,"lon":1},
                  magnetic_heading=270,heading_fresh=True,cog=0,cog_fresh=True,sog=0,sog_fresh=True)
        log=ReceiverLog(self.root/"ring",100000)
        ui=self.server(receiver_handler(log,manual_navigation=self.reader,navigation_provider=lambda:live))
        r=self.req(ui,"/api/v1/navigation")[1];self.assertEqual(r["source"],"nmea")
        self.assertEqual(r["position"],{"lat":0.0,"lon":1.0});self.assertTrue(r["position_fresh"])
        self.assertEqual(r["cog"],0);self.assertEqual(r["sog"],0);self.assertEqual(r["magnetic_heading"],270)
        live.update(position_fresh=False,heading_fresh=False,cog_fresh=False,sog_fresh=False)
        r=self.req(ui,"/api/v1/navigation")[1];self.assertEqual(r["source"],"manual")
        self.assertEqual(r["position"],{"lat":60.0,"lon":29.0});self.assertIsNone(r["cog"])
        self.store.write(None);r=self.req(ui,"/api/v1/navigation")[1];self.assertFalse(r["valid"])
        live.update(position_fresh=True,position={"lat":999,"lon":1})
        self.assertFalse(self.req(ui,"/api/v1/navigation")[1]["valid"])
