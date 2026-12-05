import io
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.request import urlopen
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
    def test_framing_truncation(self):
        frame=encode({"cursor":1},b"abc")
        self.assertEqual(read_frame(io.BytesIO(frame))[1],b"abc")
        self.assertIsNone(read_frame(io.BytesIO(b"")))
        for n in range(1,len(frame)):
            with self.assertRaises(ValueError):
                read_frame(io.BytesIO(frame[:n]))

if __name__=="__main__":
    unittest.main()
