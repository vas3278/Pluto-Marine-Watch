import tempfile
import unittest
from pathlib import Path
from pmw.audio_events import AudioEvents
from pmw.receiver_log import ReceiverLog
from protocol.framing import decode

def pcm(*samples):
    return b"".join(x.to_bytes(2,"little",signed=True) for x in samples)

class AudioEventsTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.log=ReceiverLog(Path(self.temp.name)/"rx.sqlite",100000)
        self.audio=AudioEvents(self.log,"rx","boot",{0:156800000,1:156300000},
                               preroll_samples=4,chunk_samples=3,segment_samples=12)
    def events(self):
        return [decode(frame) for _,frame in self.log.read()]
    def test_preroll_and_independent_channels(self):
        self.audio.ingest(0,0,pcm(1,2,3),False)
        self.audio.ingest(1,0,pcm(99,98),False)
        self.audio.ingest(0,3,pcm(4,5,6),False)
        self.assertEqual(self.log.bounds()["latest"],0)
        self.audio.ingest(0,6,pcm(7,8),True)
        self.audio.ingest(1,2,pcm(97),False)
        self.audio.ingest(0,8,pcm(9),False)
        records=self.events()
        self.assertEqual([h["type"] for h,p in records],["EVENT_START","AUDIO","AUDIO","EVENT_END"])
        self.assertEqual([h["sequence"] for h,p in records],list(range(4)))
        self.assertEqual(records[0][0]["monotonic_sample_index"],2)
        self.assertEqual(records[0][0]["preroll_samples"],4)
        self.assertEqual(b"".join(p for h,p in records if h["type"]=="AUDIO"),pcm(3,4,5,6,7,8))
        self.assertEqual(records[-1][0]["sample_count"],6)
        self.assertTrue(all(h["frequency_hz"]==156800000 for h,p in records))
    def test_gap_and_segment(self):
        self.audio.ingest(0,0,pcm(*range(15)),True)
        self.audio.ingest(0,20,pcm(20,21),True)
        self.audio.close()
        records=self.events()
        starts=[h for h,p in records if h["type"]=="EVENT_START"]
        ends=[h for h,p in records if h["type"]=="EVENT_END"]
        gaps=[h for h,p in records if h["type"]=="GAP"]
        self.assertEqual(len(starts),3)
        self.assertEqual([h["reason"] for h in ends],["segment_limit","gap","shutdown"])
        self.assertEqual([h["sample_count"] for h in ends],[12,3,2])
        self.assertEqual(gaps[0]["missing_samples"],5)
        self.assertEqual(starts[-1]["preroll_samples"],0)
        self.assertEqual(b"".join(p for h,p in records if h["type"]=="AUDIO"),pcm(*range(15),20,21))

if __name__=="__main__":
    unittest.main()
