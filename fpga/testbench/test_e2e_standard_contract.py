"""Host-only transport fixtures; no HDL tools required."""
import struct
import unittest
from e2e import decode_complete,standard_cases
from pmw.dma_adapter import DMAAdapter
from pmw.dma_compact import HEADER,MAGIC
from pmw.dma_pages import PAGE_MAGIC
from pmw.route_control import payload

def fixture(config):
    records=bytearray()
    for r in config["routes"]:
        ch=r["route_id"]
        records+=HEADER.pack(MAGIC,3,ch,1,16,499*config["hop"])
        records+=struct.pack("<QQ",1000+ch,500)
    for block in range(4):
        for r in config["routes"]:
            ch=r["route_id"]
            if r["kind"]=="digital":
                records+=HEADER.pack(MAGIC,2,ch,32,0,32*block)
                records+=b"".join(n.to_bytes(3,"little",signed=True) for _ in range(32)
                                  for n in (-ch-1,ch+1))
            else:
                records+=HEADER.pack(MAGIC,1,ch,32,0,32*block)
                records+=struct.pack("<32h",*([ch+1]*32))
    raw=bytearray()
    page_payload=8168
    for seq,pos in enumerate(range(0,len(records)//page_payload*page_payload,page_payload)):
        raw+=struct.pack("<QQ",PAGE_MAGIC,seq)+records[pos:pos+page_payload]+bytes(8)
    return raw

class StandardContractTests(unittest.TestCase):
    def test_dynamic_route_payload_matches_decoded_data_for_all_epochs(self):
        maps=[]
        for config in standard_cases():
            routes=config["routes"]
            self.assertEqual(list(map(int,payload(config).split())),
                [r["fft_bin"]|((r["kind"]=="digital")<<9) for r in routes])
            seen_iq=set();seen_pcm=set()
            def iq(ch,frame,i,q):
                self.assertEqual((i,q),(-ch-1,ch+1))
                seen_iq.add(routes[ch]["frequency_hz"])
            def pcm(ch,index,raw,active):
                self.assertTrue(all(x==ch+1 for x, in struct.iter_unpack("<h",raw)))
                seen_pcm.add(routes[ch]["frequency_hz"])
            reader,full,_,_=decode_complete(fixture(config),config["hop"])
            self.assertGreaterEqual(full,8192)
            adapter=DMAAdapter(config,pcm,iq,chunk_samples=32)
            for rec in reader:
                adapter.accept(rec)
            self.assertEqual(seen_pcm,{r["frequency_hz"] for r in routes if r["kind"]=="voice"})
            self.assertEqual(seen_iq,{r["frequency_hz"] for r in routes if r["kind"]=="digital"})
            maps.append((seen_pcm,seen_iq))
        self.assertEqual(len(maps),3)
        self.assertNotEqual(maps[0],maps[1])
        self.assertNotEqual(maps[1],maps[2])

    def test_dense_id_36_and_wrong_kind_fail_closed(self):
        for config in standard_cases():
            ad=DMAAdapter(config,lambda *a:None)
            with self.assertRaisesRegex(ValueError,"invalid DMA route/frame"):
                ad.accept((2,36,0,1,-1,0))
            for r in config["routes"]:
                with self.assertRaisesRegex(ValueError,"channel on .* stream"):
                    ad.accept((1 if r["kind"]=="digital" else 2,r["route_id"],0,1,0,0))

if __name__=="__main__":
    unittest.main()
