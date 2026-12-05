import io
import json
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.request import urlopen
from urllib.error import HTTPError
from pmw.audio_events import AudioEvents
from pmw.audio_archive import inspect_event
from pmw.receiver_log import ReceiverLog
from pmw.receiver_http import handler

class AudioArchiveTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.log=ReceiverLog(Path(self.temp.name)/"receiver.sqlite",100000)
        self.audio=AudioEvents(self.log,"rx","boot",{0:156800000,1:156300000},
            preroll_samples=4,chunk_samples=3,segment_samples=12)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),handler(self.log))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.base="http://127.0.0.1:"+str(self.server.server_address[1])
    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
    def test_browser_and_wav(self):
        pcm=b"".join(x.to_bytes(2,"little",signed=True) for x in range(8))
        self.audio.ingest(0,0,pcm[:8],False)
        self.audio.ingest(0,4,pcm[8:],True)
        self.audio.close()
        with urlopen(self.base+"/",timeout=3) as r:
            self.assertIn(b"Pluto Marine Watch",r.read())
        with urlopen(self.base+"/api/v1/events?frequency_hz=156800000",timeout=3) as r:
            rows=json.load(r)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["status"],"complete")
        with urlopen(self.base+"/api/v1/events/"+rows[0]["event_id"]+"/audio.wav",timeout=3) as r:
            self.assertEqual(r.headers["Content-Type"],"audio/wav")
            with wave.open(io.BytesIO(r.read()),"rb") as w:
                self.assertEqual((w.getframerate(),w.getnchannels(),w.getsampwidth()),(16000,1,2))
                self.assertEqual(w.readframes(8),pcm)
        with urlopen(self.base+"/api/v1/events?frequency_hz=156300000",timeout=3) as r:
            self.assertEqual(json.load(r),[])
    def test_incomplete_and_open(self):
        self.audio.ingest(0,0,b"\x00\x00"*9,True)
        event_id=self.log.recent_event_ids()[0]
        rows=self.log.event_records(event_id)
        summary,_=inspect_event(rows)
        self.assertEqual(summary["status"],"open")
        self.audio.close()
        rows=self.log.event_records(event_id)
        summary,data=inspect_event(rows[1:],True)
        self.assertEqual(summary["status"],"incomplete")
        self.assertIsNone(data)
        # Force retention loss while preserving the newest records.
        size=sum(len(frame) for _,frame in self.log.read())
        self.log.quota_bytes=size-1
        self.log=ReceiverLog(self.log.path,size-1)
        summary,_=inspect_event(self.log.event_records(event_id))
        self.assertEqual(summary["status"],"incomplete")
        with self.assertRaises(HTTPError) as ctx:
            urlopen(self.base+"/api/v1/events/"+event_id+"/audio.wav",timeout=3)
        self.assertEqual(ctx.exception.code,409)
        ctx.exception.close()
if __name__=="__main__":
    unittest.main()
