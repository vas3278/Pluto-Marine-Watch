import tempfile
import threading
import unittest
import json
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.request import urlopen
from urllib.error import HTTPError
from pmw.receiver_log import ReceiverLog
from pmw.receiver_http import handler

class LocalWorkspaceTest(unittest.TestCase):
    def test_direct_receiver_workspace(self):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring.sqlite",1024*1024)
            base=dict(device_id="pluto",boot_id="boot",frequency_hz=156800000,channel=16)
            def append(event,finish=True):
                h=dict(base,event_id=event)
                log.append(dict(h,type="EVENT_START",sequence=0,monotonic_sample_index=0))
                log.append(dict(h,type="AUDIO",sequence=1,monotonic_sample_index=0,codec="pcm_s16le",sample_rate_hz=16000,channels=1),b"\x01\x00"*1600)
                if finish:log.append(dict(h,type="EVENT_END",sequence=2,monotonic_sample_index=1600,sample_count=1600))
            append("first")
            server=ThreadingHTTPServer(("127.0.0.1",0),handler(log))
            thread=threading.Thread(target=server.serve_forever);thread.start()
            root="http://127.0.0.1:"+str(server.server_port)
            def get(path):
                with urlopen(root+path,timeout=5) as r:return json.load(r)
            try:
                for path,marker in [("/","historyOlder"),("/classic","listen-auto"),("/channel_history.js","openChannelHistory")]:
                    with urlopen(root+path,timeout=5) as r:self.assertIn(marker.encode(),r.read())
                prefix="/api/v1/desktop/"
                boundary=get(prefix+"auto/boundary")[0]
                self.assertTrue(boundary["local_cursor"])
                append("second",False)
                arrivals=get(prefix+"auto/arrivals?after="+str(boundary["cursor"]))
                self.assertEqual([x["id"] for x in arrivals if x["kind"]=="VOICE"],["second"])
                part=get(prefix+"auto/second/pcm")
                self.assertEqual(part["state"],"open")
                self.assertEqual(len(bytes.fromhex(part["pcm_hex"])),3200)
                latest=get(prefix+"history?frequency_hz=156800000")
                self.assertEqual(latest["id"],"first")
                self.assertIsNone(get(prefix+"history?frequency_hz=156800000&anchor=first&direction=older"))
                with urlopen(root+prefix+"events/first/audio.wav",timeout=5) as r:self.assertTrue(r.read().startswith(b"RIFF"))
                self.assertEqual(get(prefix+"health")["feed"]["state"],"local")
                self.assertTrue(get(prefix+"channels"))
                self.assertEqual(get("/api/v1/ais/targets"),[])
            finally:server.shutdown();thread.join();server.server_close()
            self.assertFalse((Path(d)/"inbox.sqlite").exists())

    def test_bounded_pcm_suffix(self):
        from pmw.local_archive import LocalArchive
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring.sqlite",1024*1024)
            archive=LocalArchive(log,"pluto",[])
            h=dict(device_id="pluto",boot_id="boot",event_id="long",frequency_hz=156800000,channel=16)
            log.append(dict(h,type="EVENT_START",sequence=0,monotonic_sample_index=0))
            expected=b""
            for i in range(50):
                pcm=bytes([i,0])*1600
                expected+=pcm
                log.append(dict(h,type="AUDIO",sequence=i+1,monotonic_sample_index=i*1600,codec="pcm_s16le",sample_rate_hz=16000,channels=1),pcm)
            part=archive.playback("long",0)
            self.assertEqual(part["state"],"open")
            self.assertLessEqual(len(bytes.fromhex(part["pcm_hex"])),65536)
            self.assertEqual(archive.playback("long",0),part)
            pos=part["next"];actual=bytes.fromhex(part["pcm_hex"])
            log.append(dict(h,type="EVENT_END",sequence=51,monotonic_sample_index=80000,sample_count=80000))
            while True:
                part=archive.playback("long",pos)
                self.assertGreater(part["next"],pos)
                self.assertLessEqual(len(bytes.fromhex(part["pcm_hex"])),65536)
                actual+=bytes.fromhex(part["pcm_hex"]);pos=part["next"]
                if part["state"]=="end":break
            self.assertEqual(actual,expected)
            self.assertEqual(archive.playback("long",999)["state"],"error")
            # Force eviction of the start, invalidating all old checkpoints.
            log.quota_bytes=5000
            log.append(dict(h,event_id="other",type="DATA"),b"x"*1000)
            result=archive.playback("long",pos)
            self.assertTrue(result is None or result["state"]=="error")

    def test_corrupt_suffix_rejected(self):
        from pmw.local_archive import LocalArchive
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring.sqlite",100000)
            archive=LocalArchive(log,"pluto",[])
            h=dict(device_id="pluto",boot_id="boot",event_id="bad",frequency_hz=156800000,channel=16)
            log.append(dict(h,type="EVENT_START",sequence=0,monotonic_sample_index=0))
            first=archive.playback("bad",0)
            self.assertEqual(first["next"],1)
            log.append(dict(h,type="AUDIO",sequence=2,monotonic_sample_index=0,codec="pcm_s16le",sample_rate_hz=16000,channels=1),b"\\x00\\x00")
            self.assertEqual(archive.playback("bad",1)["state"],"error")
