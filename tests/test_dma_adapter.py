import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from pmw.dma_adapter import RECORD,MAGIC,decode_record,records,DMAAdapter
from pmw.receiver_service import ReceiverService
from pmw.receiver_log import ReceiverLog
from pmw.audio_archive import inspect_event

def wire(kind,ch,frame,a=0,b=0,flags=0):
    return RECORD.pack((MAGIC<<32)|(1<<24)|(kind<<16)|(ch<<8)|flags,frame,a,b)

def scenario(ch,hop):
    # Three complete 500-IQ-sample metric blocks: quiet, open, close.
    # Metric records precede PCM at the same timestamp as in the prioritized mux.
    rows=[]
    for k in range(480):
        frame=((k*25+7)//8)*hop
        rows.append((frame,1,wire(1,ch,frame,k&65535)))
    for tick,flags in [(499,16),(999,19),(1499,20)]:
        frame=tick*hop
        rows.append((frame,0,wire(3,ch,frame,10000,100,flags)))
    return b"".join(row[2] for row in sorted(rows))

class DMAAdapterTest(unittest.TestCase):
    def test_wire(self):
        self.assertEqual(decode_record(wire(1,12,256,0xff85)),(1,12,256,-123,0,0))
        self.assertEqual(decode_record(wire(2,90,256,0x315fffe38)),(2,90,256,-456,789,0))
        self.assertEqual(decode_record(wire(3,12,256,10000,100,19)),(3,12,256,10000,100,19))
        with self.assertRaises(ValueError):
            list(records(io.BytesIO(b"x")))
        with self.assertRaises(ValueError):
            decode_record(wire(1,0,0,65536))
    def test_alignment(self):
        emitted=[]
        a=DMAAdapter(dict(hop=128,routes=[dict(mode="NFM")]),lambda *args:emitted.append(args))
        for rec in records(io.BytesIO(scenario(0,128))):
            a.accept(rec)
        a.finish()
        self.assertEqual([x[1] for x in emitted],[0,160,320])
        self.assertEqual([x[3] for x in emitted],[False,False,True])
        self.assertEqual(b"".join(x[2] for x in emitted),struct.pack("<480h",*range(480)))
    def test_gap(self):
        a=DMAAdapter(dict(hop=128,routes=[dict(mode="NFM")]),lambda *args:None)
        with self.assertRaisesRegex(ValueError,"PCM discontinuity"):
            a.accept((1,0,128,0,0,0))
    def test_service_archive(self):
        plan=json.loads((Path(__file__).resolve().parents[1]/"config/marine_channels_candidate.json").read_text())
        for profile in ("standard","compact"):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as d:
                log=ReceiverLog(Path(d)/"rx.sqlite",100000)
                svc=ReceiverService(log,plan,profile=profile)
                ch=next(iter(svc.audio.states))
                hop=svc.config["hop"]
                svc.consume(io.BytesIO(scenario(ch,hop)),"dma32")
                ids=log.recent_event_ids()
                self.assertEqual(len(ids),1)
                summary,pcm=inspect_event(log.event_records(ids[0]),include_pcm=True)
                self.assertTrue(summary["playable"])
                self.assertEqual(pcm,struct.pack("<480h",*range(480)))
                self.assertEqual(svc.snapshot()["radio"],"adapter_eof")
                self.assertEqual(svc.snapshot()["ingest_blocks"],3)
                self.assertFalse(svc.metric_snapshot()[svc.routes[ch]["frequency_hz"]]["rx_active"])

    def test_adapter_fault_closes_all_active_events_as_gap(self):
        from protocol.framing import encode
        plan=json.loads((Path(__file__).resolve().parents[1]/"config/marine_channels_candidate.json").read_text())
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"rx.sqlite",100000)
            svc=ReceiverService(log,plan)
            channels=list(svc.audio.states)[:2]
            blocks=[]
            for ch in channels:
                blocks.append(encode(dict(type="PCM_BLOCK",channel_id=ch,
                    sample_rate_hz=16000,sample_index=0,active=True),bytes((1,0))*160))
            with self.assertRaises(ValueError):
                svc.consume(io.BytesIO(b"".join(blocks)+b"bad"),"pmw1")
            self.assertEqual(svc.snapshot()["radio"],"adapter_error")
            self.assertEqual(svc.metric_snapshot(),{})
            self.assertEqual(len(log.recent_event_ids()),2)
            for event_id in log.recent_event_ids():
                rows=log.event_records(event_id)
                self.assertEqual([h["type"] for h,p in rows],["EVENT_START","AUDIO","GAP","EVENT_END"])
                self.assertIsNone(rows[-2][0]["missing_samples"])
                self.assertIsNone(rows[-1][0]["dropped_samples"])
                summary,pcm=inspect_event(rows,include_pcm=True)
                self.assertEqual(summary["status"],"gap")
                self.assertEqual(len(pcm),320)
            self.assertTrue(all(st.event_id is None and not st.history for st in svc.audio.states.values()))

if __name__=="__main__":
    unittest.main()
