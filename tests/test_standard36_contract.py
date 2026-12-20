"""Offline PMD1 -> PMW2 -> receiver -> durable PMW1 across plan restarts."""
import io
from pathlib import Path
import struct
import tempfile
import unittest

from pmw.dma_compact import HEADER, MAGIC
from pmw.dma_pages import PAGE_BYTES, PAGE_MAGIC
from pmw.receiver_log import ReceiverLog
from pmw.receiver_service import ReceiverService


def request(base, tag, parity):
    return dict(lo_hz=base, channels=[
        dict(frequency_hz=base+25_000*k, channel=f"{tag}-{k:02}",
             mode="IQ" if k and k % 2 == parity else "NFM")
        for k in range(36)
    ])


def pages(config, fault_second_page=False):
    hop=config["hop"]
    iq=[c["route_id"] for c in config["routes"] if c["kind"]=="digital"]
    voice=config["routes"][0]
    assert voice["route_id"]==0 and voice["kind"]=="voice"
    def packet(kind, ch, count, start, payload, flags=0):
        return HEADER.pack(MAGIC,kind,ch,count,flags,start)+payload
    payloads=[]
    for ch in [0]+iq[:6]:
        payloads.append(packet(3,ch,1,499*hop,struct.pack("<QQ",900,12),17))
    payloads.append(packet(3,0,1,999*hop,struct.pack("<QQ",900,12),17))
    for n in range(6):
        payloads.append(packet(1,0,32,32*n,struct.pack("<32h",*range(32))))
    for n in range(75):
        ch=iq[n%len(iq)]
        values=b"\x01\x00\x00\xff\xff\xff"*32
        payloads.append(packet(2,ch,32,32*(n//len(iq)),values))
    payload=b"".join(payloads)
    size=PAGE_BYTES-24
    assert len(payload)==2*size
    return io.BytesIO(b"".join(
        struct.pack("<QQ",PAGE_MAGIC,i)+payload[i*size:(i+1)*size]+
        struct.pack("<Q",int(fault_second_page and i==1))
        for i in range(2)))


class Standard36Contract(unittest.TestCase):
    def test_restart_changes_dense_route_mapping_without_relabelling_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            log=ReceiverLog(Path(directory)/"history.sqlite",1_000_000)
            previous_plan=None
            for base,tag,parity in [(330_000_000,"A",1),(331_000_000,"B",0)]:
                service=ReceiverService(log,request(base,tag,parity),device_id="test36")
                self.assertEqual(len(service.routes),36)
                self.assertNotEqual(service.config["plan_id"],previous_plan)
                previous_plan=service.config["plan_id"]
                service.consume(pages(service.config),"dma_pages")
                health=service.snapshot()
                self.assertEqual(health["digital_iq_samples"],75*32)
                self.assertEqual(health["radio"],"adapter_eof")
                self.assertEqual(service.metric_snapshot()[base]["power_sum"],900)
            by_frequency={}
            for ident in log.recent_event_ids():
                records=list(log.event_records(ident))
                h=records[0][0]
                self.assertEqual(h["channel"],0)
                self.assertTrue(all(row[0]["plan_id"]==h["plan_id"] for row in records))
                by_frequency[h["frequency_hz"]]=(h["channel_label"],h["plan_id"],h["boot_id"])
            self.assertEqual({f:x[0] for f,x in by_frequency.items()},
                             {330_000_000:"A-00",331_000_000:"B-00"})
            self.assertEqual(len({x[1] for x in by_frequency.values()}),2)
            self.assertEqual(len({x[2] for x in by_frequency.values()}),2)

    def test_fault_does_not_turn_into_next_plan_or_keep_live_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            log=ReceiverLog(Path(directory)/"history.sqlite",1_000_000)
            service=ReceiverService(log,request(330_000_000,"A",1))
            with self.assertRaisesRegex(ValueError,"DMA page fault"):
                service.consume(pages(service.config,fault_second_page=True),"dma_pages")
            self.assertEqual(service.snapshot()["radio"],"adapter_error")
            self.assertEqual(service.metric_snapshot(),{})

if __name__=="__main__":
    unittest.main()
