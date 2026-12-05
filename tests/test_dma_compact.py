import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from pmw.dma_compact import HEADER,MAGIC,compact_records
from pmw.receiver_service import ReceiverService
from pmw.receiver_log import ReceiverLog
from pmw.audio_archive import inspect_event

def packet(kind,ch,count,start,payload,flags=0):
    return HEADER.pack(MAGIC,kind,ch,count,flags,start)+payload

class CompactDMATest(unittest.TestCase):
    def test_signed_iq(self):
        values=[(-8388608,8388607),(-1,0)]*16
        data=b"".join(v.to_bytes(3,"little",signed=True) for pair in values for v in pair)
        actual=list(compact_records(io.BytesIO(packet(2,7,32,0,data)),256))
        self.assertEqual(actual,[(2,7,k*256,i,q,0) for k,(i,q) in enumerate(values)])
    def test_pcm_floor_timestamp(self):
        actual=list(compact_records(io.BytesIO(packet(1,0,32,0,bytes(64))),128))
        self.assertEqual([r[2]//128 for r in actual[:9]],[0,3,6,9,12,15,18,21,25])
    def test_bad_records(self):
        for raw in (b"PMW2",packet(1,0,31,0,bytes(64)),packet(1,0,32,0,bytes(63)),packet(3,0,1,0,struct.pack("<QQ",1<<58,0),16)):
            with self.subTest(raw=raw),self.assertRaises(ValueError):
                list(compact_records(io.BytesIO(raw),128))
    def test_service(self):
        plan=json.loads((Path(__file__).resolve().parents[1]/"config/marine_channels_candidate.json").read_text())
        for profile in ("standard","compact"):
            with self.subTest(profile=profile),tempfile.TemporaryDirectory() as d:
                log=ReceiverLog(Path(d)/"rx.sqlite",100000)
                svc=ReceiverService(log,plan,profile=profile)
                ch=next(iter(svc.audio.states))
                hop=svc.config["hop"]
                parts=[]
                for block in range(15):
                    start=block*32
                    parts.append(packet(1,ch,32,start,struct.pack("<32h",*range(start,start+32))))
                    if block%5==4:
                        flags=(16,19,20)[block//5]
                        parts.append(packet(3,ch,1,((block//5+1)*500-1)*hop,struct.pack("<QQ",10000,100),flags))
                svc.consume(io.BytesIO(b"".join(parts)),"dma_compact")
                self.assertEqual(svc.snapshot()["radio"],"adapter_eof")
                ids=log.recent_event_ids()
                self.assertEqual(len(ids),1)
                summary,pcm=inspect_event(log.event_records(ids[0]),include_pcm=True)
                self.assertTrue(summary["playable"])
                self.assertEqual(pcm,struct.pack("<480h",*range(480)))
if __name__=="__main__":
    unittest.main()
