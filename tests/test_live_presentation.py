"""Current-head stream & playback-copy tests (no physical Pluto)."""
import io,struct,tempfile,threading,time,unittest,wave
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
from pmw.receiver_log import ReceiverLog
from pmw.live_audio import LiveAudio
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer
from pmw.audio_archive import presentation_pcm, presentation_markers
from pmw.local_archive import LocalArchive
from protocol.framing import read_frame

class LivePresentation(unittest.TestCase):
    def test_selected_live_head_timestamp_and_pressure(self):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring",100000)
            live=LiveAudio(capacity=16)
            f=156800000
            plan={"channels":[dict(frequency_hz=f,mode="NFM",channel=16)],"status":"test"}
            live.publish(f,b"\x01\x00",True)
            pressure={"dma_reader_queued":0,"radio":"adapter_connected","dma_reader_backend":"native","dma_reader_stats_age_ms":0}
            with BoundedHTTPServer(("127.0.0.1",0),handler(log,channel_plan=plan,live=live,tail_seconds=1,
                        receiver_priority=True,status_provider=lambda:dict(pressure)),quiet_requests=True) as server:
                thread=threading.Thread(target=server.serve_forever);thread.start()
                url=f"http://127.0.0.1:{server.server_port}/api/v1/listen?frequency_hz={f}&realtime=1"
                try:
                    with self.assertRaises(HTTPError) as e:urlopen(url+"&after=0",timeout=1)
                    self.assertEqual(e.exception.code,400)
                    with urlopen(url,timeout=2) as r:
                        live.publish(f,b"\x02\x00",True)
                        h,p=read_frame(r)
                        while h["type"]=="LIVE_CURSOR":h,p=read_frame(r)
                        self.assertEqual((h["cursor"],p),(2,b"\x02\x00"))
                        self.assertIn("published_ms",h);self.assertLessEqual(h["age_ms"],250)
                        pressure["dma_reader_queued"]=100
                        h,p=read_frame(r)
                        while h["type"]=="LIVE_CURSOR":h,p=read_frame(r)
                        self.assertEqual((h["type"],h["reason"]),("GAP","receiver_busy"))
                    with self.assertRaises(HTTPError) as e:urlopen(url,timeout=1)
                    self.assertEqual(e.exception.code,503)
                    # Original Classic API shape unchanged.
                    _,rows=live.read(0,0)
                    self.assertEqual(rows[0],(1,f,b"\x01\x00",True))
                finally:server.shutdown();thread.join()
    def test_single_route_does_not_stream_unrelated_pcm_or_roll_over(self):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring",1000000)
            live=LiveAudio(capacity=16);live.set_idle_retention(False)
            f=156800000
            plan={"channels":[dict(frequency_hz=f,mode="NFM",channel=16)],"status":"test"}
            server=BoundedHTTPServer(("127.0.0.1",0),handler(log,channel_plan=plan,live=live,tail_seconds=.05,
                continuous_live=True),quiet_requests=True)
            thread=threading.Thread(target=server.serve_forever);thread.start()
            try:
                url=f"http://127.0.0.1:{server.server_port}/api/v1/listen?frequency_hz={f}&realtime=1"
                with urlopen(url,timeout=2) as r:
                    # No selected PCM until well beyond the old artificial lease.
                    for _ in range(25):
                        live.publish_many([(100+i,b"\x01\x00"*640,False) for i in range(23)])
                        time.sleep(.005)
                    live.publish(f,b"\x02\x00"*640,True)
                    cursor_count=0
                    h,p=read_frame(r)
                    while h["type"]=="LIVE_CURSOR":
                        cursor_count+=1;h,p=read_frame(r)
                    self.assertEqual((h["type"],h["frequency_hz"],h["cursor"],p),("LIVE_PCM",f,576,b"\x02\x00"*640))
                    # A 100 ms idle heartbeat, not one write per other channel/page.
                    self.assertLessEqual(cursor_count,3)
                    self.assertEqual(len(live.records),0)
            finally:server.shutdown();server.server_close();thread.join()
            deadline=time.monotonic()+1
            while live._selected and time.monotonic()<deadline:time.sleep(.02)
            self.assertFalse(live._selected)

    def test_archive_presentation_raw_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring",1000000)
            f=156800000;start=0;trigger=16000
            base=dict(device_id="pluto",boot_id="b",event_id="e",frequency_hz=f,channel=16)
            log.append(dict(base,type="EVENT_START",sequence=0,monotonic_sample_index=start,trigger_sample_index=trigger,preroll_samples=16000))
            noise=struct.pack("<h",1000)*16000;speech=struct.pack("<h",20000)*1600
            raw=noise+speech
            log.append(dict(base,type="AUDIO",sequence=1,monotonic_sample_index=0,codec="pcm_s16le",sample_rate_hz=16000,channels=1),raw)
            log.append(dict(base,type="EVENT_END",sequence=2,monotonic_sample_index=17600,sample_count=17600,reason="squelch"))
            archive=LocalArchive(log,"pluto",[])
            def pcm(blob):
                with wave.open(io.BytesIO(blob)) as w:return w.readframes(w.getnframes())
            self.assertEqual(pcm(archive.audio("e")),raw)
            played=pcm(archive.audio("e",presentation=True))
            self.assertEqual(len(played)//2,1920+1600)
            self.assertEqual(struct.unpack_from("<h",played,1920*2)[0],20000)
            self.assertEqual(struct.unpack_from("<h",played,len(played)-2)[0],0)
            self.assertEqual(pcm(archive.audio("e")),raw)
            self.assertIsNone(presentation_markers({"monotonic_sample_index":0,"trigger_sample_index":16000,"preroll_samples":5})["preroll_samples"])
            self.assertEqual(presentation_pcm(raw,{"preroll_samples":None}),raw)
            played_gap=presentation_pcm(raw,{"preroll_samples":16000,"status":"gap","reason":"gap"})
            self.assertEqual(played_gap[-2:],raw[-2:])

if __name__=="__main__":unittest.main()
