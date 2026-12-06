import tempfile
import unittest
from pathlib import Path
from pmw.audio_bench import blocks,SCENARIO,BLOCK
from pmw.desktop_inbox import Inbox
from pmw.desktop_archive import DesktopArchive

class AudioBenchTest(unittest.TestCase):
    def test_overlap_archive_and_growing_pcm(self):
        with tempfile.TemporaryDirectory() as d:
            inbox=Inbox(Path(d)/"bench.sqlite")
            archive=DesktopArchive(inbox)
            expected={}
            for tick,records in blocks("test"):
                inbox.commit("bench","test",records)
                for h,p in records:
                    if h["type"]=="AUDIO":expected.setdefault(h["event_id"],bytearray()).extend(p)
                if tick==50:
                    rows=archive.arrivals()
                    self.assertEqual([x["frequency_hz"] for x in rows],[s[1] for s in SCENARIO])
                    self.assertEqual(archive.playback(rows[0]["id"])["state"],"open")
            arrivals=archive.arrivals()
            self.assertEqual(len(arrivals),3)
            for row,scenario in zip(arrivals,SCENARIO):
                ch,freq,start,length,tone=scenario
                pos=0;actual=bytearray()
                while True:
                    data=archive.playback(row["id"],pos)
                    actual.extend(bytes.fromhex(data["pcm_hex"]))
                    self.assertGreater(data["next"],pos)
                    pos=data["next"]
                    if data["state"]=="end":break
                self.assertEqual(actual,expected[ch])
                self.assertEqual(len(actual),length*BLOCK*2)
            self.assertTrue(all(x["simulated"] and x["playable"] for x in archive.list()))
