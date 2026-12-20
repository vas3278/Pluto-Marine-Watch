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
from pmw.desktop_inbox import Inbox
from pmw.desktop_archive import DesktopArchive
from pmw.server import Store,handler

class DesktopArchiveTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        self.inbox=Inbox(root/"inbox.sqlite")
        self.archive=DesktopArchive(self.inbox)
        self.store=Store(root/"ui.sqlite")
    def voice(self,source="rx",archive="a",boot="b",event="e",finish=True,
              frequency=156800000,channel=16,**metadata):
        base=dict(device_id=source,boot_id=boot,event_id=event,frequency_hz=frequency,channel=channel,**metadata)
        pcm=b"\x01\x00\xff\xff"*800
        records=[(dict(base,cursor=1,sequence=0,type="EVENT_START",monotonic_sample_index=0),b""),
                 (dict(base,cursor=2,sequence=1,type="AUDIO",monotonic_sample_index=0,codec="pcm_s16le",sample_rate_hz=16000,channels=1),pcm)]
        if finish:
            records.append((dict(base,cursor=3,sequence=2,type="EVENT_END",monotonic_sample_index=1600,sample_count=1600),b""))
        self.inbox.commit(source,archive,records)
        return pcm
    def test_namespace_replay_and_wav(self):
        pcm=self.voice()
        self.voice(archive="b",finish=False)
        rows=self.archive.list()
        self.assertEqual(len(rows),2)
        good=next(x for x in rows if x["playable"])
        bad=next(x for x in rows if not x["playable"])
        self.assertNotEqual(good["id"],bad["id"])
        self.assertEqual(good["duration_ms"],100)
        self.assertEqual(bad["status"],"open")
        with wave.open(io.BytesIO(self.archive.audio(good["id"])),"rb") as w:
            self.assertEqual(w.getframerate(),16000)
            self.assertEqual(w.readframes(1600),pcm)
        with self.assertRaises(ValueError):self.archive.audio(bad["id"])
        self.assertEqual(len(DesktopArchive(self.inbox).list()),2)
        self.assertEqual(self.archive.list(156650000),[])
    def test_http_and_loss(self):
        self.voice()
        self.inbox.mark_loss("rx","a",5)
        server=ThreadingHTTPServer(("127.0.0.1",0),handler(self.store,archive=self.archive))
        thread=threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            base="http://127.0.0.1:"+str(server.server_port)
            with urlopen(base+"/api/v1/desktop/events") as r:row=json.load(r)[0]
            with urlopen(base+"/api/v1/desktop/events/"+row["id"]+"/audio.wav") as r:
                self.assertEqual(r.headers.get_content_type(),"audio/wav")
                self.assertTrue(r.read().startswith(b"RIFF"))
            with urlopen(base+"/api/v1/desktop/health") as r:
                self.assertEqual(json.load(r)["archive"]["lost_records"],2)
            with self.assertRaises(HTTPError) as err:urlopen(base+"/api/v1/desktop/events/"+("0"*64)+"/audio.wav")
            self.assertEqual(err.exception.code,404)
            err.exception.close()
        finally:
            server.shutdown();thread.join();server.server_close()
    def test_data_not_audio(self):
        self.inbox.commit("rx","a",[(dict(cursor=1,device_id="rx",boot_id="b",event_id="d",type="DATA",frequency_hz=161975000,format="AIS",integrity_valid=True),b"raw")])
        row=self.archive.list()[0]
        self.assertEqual(row["kind"],"DATA")
        self.assertEqual(row["status"],"validated")
        self.assertFalse(row["playable"])
        with self.assertRaises(ValueError):self.archive.audio(row["id"])

    def test_growing_playback_and_boundary(self):
        pcm=self.voice(finish=False)
        self.assertEqual(self.archive.boundary(),[dict(source="rx",archive="a",cursor=2)])
        arrivals=self.archive.arrivals()
        self.assertEqual(len(arrivals),1)
        ident=arrivals[0]["id"]
        self.assertEqual(arrivals[0]["first_cursor"],1)
        part=self.archive.playback(ident)
        self.assertEqual(part["state"],"open")
        self.assertEqual(bytes.fromhex(part["pcm_hex"]),pcm)
        self.assertEqual(part["next"],2)
        base=dict(device_id="rx",boot_id="b",event_id="e",frequency_hz=156800000,channel=16)
        self.inbox.commit("rx","a",[(dict(base,cursor=3,sequence=2,type="EVENT_END",monotonic_sample_index=1600,sample_count=1600),b"")])
        end=self.archive.playback(ident,part["next"])
        self.assertEqual(end["state"],"end")
        self.assertEqual(end["pcm_hex"],"")
        self.assertEqual(self.archive.arrivals(arrivals[0]["ordinal"]),[])

    def test_catalogue_and_archive_keep_device_local_routes_distinct(self):
        extra=155000000
        # Both radios can emit the same dense ID, event ID, boot and cursor.
        self.voice("north",frequency=156800000,channel=4,channel_label="OLD NORTH",plan_id="old")
        self.voice("south",frequency=extra,channel=4,channel_label="CUSTOM S",plan_id="custom")
        self.voice("west",frequency=extra,channel=4,channel_label="CUSTOM W",plan_id="other")
        server=ThreadingHTTPServer(("127.0.0.1",0),handler(self.store,archive=self.archive))
        thread=threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        root="http://127.0.0.1:"+str(server.server_port)+"/api/v1/desktop/"
        def get(path):
            with urlopen(root+path,timeout=5) as r:
                return json.load(r)
        channels=get("channels")
        catalogue=[c for c in channels if not c.get("archive_only")]
        self.assertEqual(len(catalogue),93)
        self.assertEqual([x for x in channels if x.get("archive_only")],
                         [dict(frequency_hz=extra,channel=None,mode="ARCHIVE",
                               archive_only=True,has_voice=True)])
        rows=get("events")
        self.assertEqual(len({x["id"] for x in rows}),3)
        self.assertEqual({(x["device_id"],x["frequency_hz"],x["channel"],x["channel_label"],x["plan_id"])
                          for x in rows},
                         {("north",156800000,4,"OLD NORTH","old"),
                          ("south",extra,4,"CUSTOM S","custom"),
                          ("west",extra,4,"CUSTOM W","other")})
        self.assertEqual({x["device_id"] for x in get("events?frequency_hz="+str(extra))},
                         {"south","west"})
        item=next(x for x in rows if x["device_id"]=="south")
        current=get("history?frequency_hz="+str(extra)+"&direction=current&anchor="+item["id"])
        self.assertEqual((current["device_id"],current["channel_label"]),("south","CUSTOM S"))
        self.assertEqual(get("auto/"+item["id"]+"/pcm")["summary"]["plan_id"],"custom")

    def test_activity_independent_of_playback(self):
        self.voice(finish=False)
        rows=self.archive.activity()
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["state"],"receiving")
        self.assertIsNone(rows[0]["signal_dbfs"])
        self.assertIsNone(rows[0]["utc"])
        self.voice()
        self.assertEqual(self.archive.activity()[0]["state"],"recorded")

    def test_channel_history(self):
        def event(name,frequency=156800000,complete=True):
            cursor=self.inbox.cursor("rx","history")
            base=dict(device_id="rx",boot_id="boot",event_id=name,frequency_hz=frequency,channel=16)
            records=[(dict(base,cursor=cursor+1,sequence=0,type="EVENT_START",monotonic_sample_index=0),b""),
                     (dict(base,cursor=cursor+2,sequence=1,type="AUDIO",monotonic_sample_index=0,codec="pcm_s16le",sample_rate_hz=16000,channels=1),b"\x00\x00")]
            if complete:
                records.append((dict(base,cursor=cursor+3,sequence=2,type="EVENT_END",monotonic_sample_index=1,sample_count=1),b""))
            self.inbox.commit("rx","history",records)
        f=156800000
        event("first")
        event("other",156650000)
        event("second")
        event("open",complete=False)
        last=self.archive.history(f)
        self.assertEqual(last["event_id"],"second")
        older=self.archive.history(f,last["id"],"older")
        self.assertEqual(older["event_id"],"first")
        self.assertIsNone(self.archive.history(f,older["id"],"older"))
        self.assertIsNone(self.archive.history(f,last["id"],"newer"))
        event("third")
        self.assertEqual(self.archive.history(f,last["id"],"current")["id"],last["id"])
        self.assertEqual(self.archive.history(f,last["id"],"newer")["event_id"],"third")
        self.assertEqual(self.archive.history(f,older["id"],"newer")["id"],last["id"])
        self.assertRaises(ValueError,self.archive.history,156650000,last["id"],"older")
        self.assertIsNone(self.archive.history(156625000))
