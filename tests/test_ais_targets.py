import unittest
from pmw.ais_targets import AISTargetStore,decode,AIS_TEXT

def frame(n,kind,mmsi=123456700,fields=()):
    bits=[0]*n
    for start,count,value in [(0,6,kind),(8,30,mmsi),*fields]:
        value &= (1<<count)-1
        for k in range(count):bits[start+k]=(value>>(count-k-1))&1
    bits += [0]*((-n)%8)
    return bytes(sum(bits[i+j]<<(7-j) for j in range(8)) for i in range(0,len(bits),8))

def text_fields(start,s,n):
    return [(start+6*i,6,ord(v)&63) for i,v in enumerate(s.ljust(n,"@"))]

class TestTargets(unittest.TestCase):
    def test_positions_unknowns_disabled(self):
        self.assertEqual(len(AIS_TEXT),64)
        for k,n in [(1,168),(2,168),(3,168),(18,168),(19,312)]:
            a=k<4
            d=decode(frame(n,k,fields=[(61 if a else 57,28,-18000000),(89 if a else 85,27,36000000),
                (50 if a else 46,10,75),(116 if a else 112,12,1234),(128 if a else 124,9,511)]),n)[1]
            self.assertEqual(d["position"],{"lon":-30.0,"lat":60.0});self.assertEqual(d["sog"],7.5);self.assertEqual(d["cog"],123.4)
            self.assertIsNone(d["heading"])
        t=AISTargetStore()
        self.assertFalse(t.accept(frame(168,4),168,161975000))
        self.assertEqual(t.raw_frames()[0]["message_type"],4)
        self.assertEqual(t.health()["ais_stats"]["unknown_type"],1)
        self.assertFalse(t.accept(b"\x80",1,162025000))
        self.assertEqual(t.raw_frames()[0]["bit_length"],1)
        self.assertEqual(t.health()["ais_stats"]["malformed"],1)
        off=AISTargetStore(enabled=False)
        self.assertFalse(off.accept(frame(168,1),168,161975000))
        self.assertEqual(off.health()["ais"],"not_connected")
        self.assertEqual(off.targets(),[])
    def test_invalid_and_static(self):
        t=AISTargetStore()
        self.assertTrue(t.accept(frame(168,1,fields=[(61,28,108600000),(89,27,54600000),(50,10,1023),(116,12,3600)]),168,161975000))
        self.assertIsNone(t.targets()[0]["position"]);self.assertTrue(t.targets()[0]["stale"])
        self.assertIsNone(t.targets()[0]["sog"]);self.assertIsNone(t.targets()[0]["cog"])
        self.assertTrue(t.accept(frame(424,5,fields=text_fields(112,"VESSEL",20)+text_fields(70,"CALL",7)),424,162025000))
        self.assertEqual(t.targets()[0]["name"],"VESSEL")
        self.assertTrue(t.accept(frame(160,24,fields=text_fields(40,"NEW NAME",20)),160,162025000))
        self.assertTrue(t.accept(frame(168,24,fields=[(38,2,1)]+text_fields(90,"ABCD",7)),168,162025000))
        self.assertEqual(t.targets()[0]["name"],"NEW NAME");self.assertEqual(t.targets()[0]["callsign"],"ABCD")
        self.assertFalse(t.accept(frame(160,24,fields=[(38,2,3)]),160,162025000))
        self.assertEqual(t.health()["ais_stats"]["malformed"],1)
    def test_age_bounds(self):
        now=[0];t=AISTargetStore(capacity=2,raw_capacity=2,stale_seconds=5,expire_seconds=10,clock=lambda:now[0])
        self.assertEqual(t.health()["ais"],"waiting_signal")
        for m in (1,2,3):t.accept(frame(168,18,m),168,161975000)
        self.assertEqual([x["mmsi"] for x in t.targets()],["000000003","000000002"])
        self.assertEqual(len(t.raw_frames()),2)
        now[0]=6;t.accept(frame(160,24,3),160,162025000)
        self.assertTrue(t.targets()[0]["stale"]);self.assertFalse(t.targets()[0]["utc_synchronised"])
        now[0]=70;self.assertEqual(t.targets(),[]);self.assertEqual(t.health()["ais"],"waiting_signal")
    def test_http_and_visible_main(self):
        import json,tempfile,threading
        from http.server import ThreadingHTTPServer
        from urllib.request import urlopen
        from pathlib import Path
        from pmw.receiver_http import handler
        from pmw.receiver_log import ReceiverLog
        store=AISTargetStore()
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring.sqlite",1024*1024)
            server=ThreadingHTTPServer(("127.0.0.1",0),handler(log,ais_provider=store))
            thread=threading.Thread(target=server.serve_forever);thread.start()
            base="http://127.0.0.1:"+str(server.server_port)
            def get(path):
                with urlopen(base+path,timeout=4) as r:return r.read()
            try:
                self.assertEqual(json.loads(get("/api/v1/ais/targets")),[])
                self.assertEqual(json.loads(get("/api/v1/health"))["ais"],"waiting_signal")
                store.accept(frame(168,1,fields=[(61,28,18000000),(89,27,36000000)]),168,161975000)
                store.accept(frame(160,24,fields=text_fields(40,"TEST VESSEL",20)),160,162025000)
                targets=json.loads(get("/api/v1/ais/targets"))
                self.assertEqual(targets[0]["name"],"TEST VESSEL")
                self.assertEqual(targets[0]["position"],{"lon":30.0,"lat":60.0})
                self.assertFalse(json.loads(get("/api/v1/navigation"))["valid"])
                self.assertNotIn("distance_nm",targets[0])
                self.assertEqual(len(json.loads(get("/api/v1/ais/raw"))),2)
                self.assertEqual(json.loads(get("/api/v1/health"))["ais"],"receiving")
                self.assertIn(b'/ais_targets.js',get("/"))
                self.assertIn(b'PMWAIS',get("/ais_targets.js"))
            finally:server.shutdown();thread.join();server.server_close()
