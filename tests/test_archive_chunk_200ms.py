"""Preserve PCM and event boundaries while reducing all-open archive record overhead."""
import hashlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from pmw.receiver_log import ReceiverLog
from pmw.audio_events import AudioEvents
from protocol.framing import decode

class ArchiveChunk(unittest.TestCase):
    def run_case(self,chunk,batch_bytes):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring",16000000);writer=log.ingest_writer()
            writer.MAX_BYTES=batch_bytes;stats=[];writer.telemetry=lambda *x:stats.append(x)
            a=AudioEvents(writer,"device","boot",{ch:156000000+25000*ch for ch in range(24)},chunk_samples=chunk)
            elapsed=0.;start=time.process_time()
            with patch("pmw.receiver_log.monotonic",lambda:elapsed):
                for block in range(600):
                    elapsed=block/100
                    for ch in range(24):
                        pcm=((ch+block)%32768).to_bytes(2,"little")*160
                        a.ingest(ch,block*160,pcm,True)
                    writer.flush_if_due()
                a.close();writer.close()
            seconds=time.process_time()-start
            hashes={ch:hashlib.sha256() for ch in a.frequencies}
            starts={};ends={};n_audio=0
            with log.connect_read() as db:
                for record, in db.execute("SELECT record FROM receiver_log ORDER BY cursor"):
                    h,p=decode(record);ch=h["channel"]
                    if h["type"]=="EVENT_START":starts[ch]=h["monotonic_sample_index"]
                    if h["type"]=="AUDIO":hashes[ch].update(p);n_audio+=1
                    if h["type"]=="EVENT_END":ends[ch]=(h["monotonic_sample_index"],h["sample_count"])
            return dict(pcm={ch:x.hexdigest() for ch,x in hashes.items()},starts=starts,ends=ends,audio=n_audio,tx=sum(1 for r in stats if r[1]),cpu=round(seconds,3))
    def test_double_chunk_same_pcm(self):
        a,b=self.run_case(1600,128*1024),self.run_case(3200,256*1024)
        self.assertEqual(a["pcm"],b["pcm"]);self.assertEqual(a["starts"],b["starts"]);self.assertEqual(a["ends"],b["ends"])
        self.assertEqual(a["audio"],2*b["audio"])
        self.assertLess(b["tx"],a["tx"]*.8)
        print("ALL-OPEN CHUNK 100→200 ms",{k:a[k] for k in ("audio","tx","cpu")},{k:b[k] for k in ("audio","tx","cpu")})
