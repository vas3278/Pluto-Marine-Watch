import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.request import urlopen
from urllib.error import HTTPError
from pmw.live_audio import LiveAudio
from pmw.receiver_log import ReceiverLog
from pmw.receiver_http import handler
from protocol.framing import read_frame

class LiveAudioTest(unittest.TestCase):
    def test_bounded_ring(self):
        live=LiveAudio(2)
        for k in range(3):
            live.publish(156800000,bytes([k,0]),True)
        floor,rows=live.read(0,0)
        self.assertEqual(floor,1)
        self.assertEqual([r[0] for r in rows],[2,3])
        self.assertEqual(live.read(3,0),(1,[]))

    def test_selected_ring_sparse_cursors_and_multiple_listeners(self):
        live=LiveAudio(3);live.set_idle_retention(False)
        f=156800000;other=156300000
        self.assertEqual(live.subscribe_selected(f),0)
        self.assertEqual(live.subscribe_selected(other),0)
        # 23 other channels must not wake/evict f or create a false GAP.
        for _ in range(20):live.publish_many([(100+i,b"\x01\x00",False) for i in range(23)])
        self.assertEqual(live.read_selected(f,0,0),(0,[]))
        self.assertEqual(live.read_selected(other,0,0),(0,[]))
        live.publish_many([(f,b"\x02\x00",True),(other,b"\x03\x00",False)])
        floor,rows=live.read_selected(f,0,0);self.assertEqual(floor,0)
        self.assertEqual([x[:4] for x in rows],[(461,f,b"\x02\x00",True)])
        self.assertEqual(live.subscribe_selected(f),462)
        self.assertEqual(live.read_selected(f,462,0),(0,[]))
        self.assertEqual(len(live.records),0)
        for _ in range(3):live.publish(f,b"\x04\x00",True)
        floor,rows=live.read_selected(f,0,0)
        self.assertEqual((floor,[x[0] for x in rows]),(461,[463,464,465]))
        self.assertEqual(live.read_selected(other,0,0)[1][0][0],462)
        live.unsubscribe_selected(f);live.unsubscribe_selected(other)
        self.assertEqual(len(live._selected),1)
        self.assertEqual(live.subscribe(),465)
        live.publish_many([(other,b"\x00\x00",True),(f,b"\x01\x00",False)])
        self.assertEqual([x[0] for x in live.read(465,0)[1]],[466,467])
        self.assertEqual(live.read_selected(f,465,0)[1][0][0],467)
        live.unsubscribe();live.unsubscribe_selected(f)
        self.assertEqual((len(live.records),len(live._selected)),(0,0))

    def test_http_filter_and_gap(self):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"rx.sqlite",10000)
            live=LiveAudio(3)
            live.publish(156800000,b"\x00\x00",True)
            live.publish(156300000,b"\x01\x00",True)
            live.publish(156800000,b"\x02\x00",True)
            live.publish(156525000,b"\x03\x00",True)
            server=ThreadingHTTPServer(("127.0.0.1",0),handler(log,live=live,tail_seconds=.3))
            server.daemon_threads=False
            thread=threading.Thread(target=server.serve_forever)
            thread.start()
            base="http://127.0.0.1:"+str(server.server_address[1])
            try:
                with urlopen(base+"/api/v1/listen?frequency_hz=156800000&after=0",timeout=3) as r:
                    h,p=read_frame(r)
                    self.assertEqual((h["type"],h["cursor"]),("GAP",1))
                    h,p=read_frame(r)
                    self.assertEqual((h["type"],h["cursor"],p),("LIVE_PCM",3,b"\x02\x00"))
                    h,p=read_frame(r)
                    self.assertEqual((h["type"],h["cursor"]),("LIVE_CURSOR",4))
                with urlopen(base+"/api/v1/listen?frequency_hz=0&after=1",timeout=3) as r:
                    self.assertEqual(read_frame(r)[0]["frequency_hz"],156300000)
                    self.assertEqual(read_frame(r)[0]["frequency_hz"],156800000)
                    self.assertEqual(read_frame(r)[0]["type"],"LIVE_CURSOR")
                with self.assertRaises(HTTPError) as err:
                    urlopen(base+"/api/v1/listen?frequency_hz=156525000",timeout=3)
                self.assertEqual(err.exception.code,400)
                err.exception.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

if __name__=="__main__":
    unittest.main()
