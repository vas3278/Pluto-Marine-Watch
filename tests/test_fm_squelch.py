"""Native FM SQL contract. Fixture signal is synthetic, not RF qualification."""
import ctypes as C
import math
import os
from pathlib import Path
import random
import struct
import tempfile
import unittest
from unittest.mock import patch
from pmw.fm_squelch import open_library, Stream, FMSquelch, MODE
from pmw.plan_builder import build,factory_request
from pmw.receiver_service import ReceiverService
from pmw.receiver_log import ReceiverLog

LIB=os.environ.get("PMW_TEST_FM_SQL_LIB")
def tone(seconds=1,amp=6000,freq=1000,noise=0,mod=False):
    rng=random.Random(27)
    return b"".join(struct.pack("<h",max(-32768,min(32767,round(
        amp*(.55+.45*math.sin(2*math.pi*5*n/16000) if mod else 1)*math.sin(2*math.pi*freq*n/16000)
        +rng.gauss(0,noise))))) for n in range(round(16000*seconds)))

@unittest.skipUnless(LIB,"build native FM SQL companion first")
class FMTest(unittest.TestCase):
    def setUp(self):self.lib=open_library(LIB)
    def feed(self,s,data,rf=True,step=160):
        rows=[];start=s.next_index or 0
        for n in range(0,len(data)//2,step):
            s.feed(start+n,data[2*n:2*(n+step)],rf,
                lambda at,p,a:rows.append((at,p,a)))
        self.assertEqual(b"".join(r[1] for r in rows),data)
        return rows
    def test_quieting_hysteresis_attack_release_and_no_threshold_freeze(self):
        s=Stream(self.lib)
        noisy=tone(.6,amp=11000,freq=4500,noise=3000)
        clean=tone(.6,amp=10000,noise=300)
        self.feed(s,noisy);self.assertFalse(s.active)
        start=s.next_index
        rows=self.feed(s,clean,step=73)
        first=next(r[0] for r in rows if r[2])
        self.assertGreaterEqual(first-start,480);self.assertLessEqual(first-start,800)
        self.assertTrue(s.active)
        self.feed(s,noisy);self.assertFalse(s.active)
        self.feed(s,clean);self.assertTrue(s.active)
        # Repeated changes in gain/noise don't depend on first quiet floor.
        self.feed(s,noisy*2);self.assertFalse(s.active)
    def test_validity_and_independent_envelope(self):
        s=Stream(self.lib)
        self.feed(s,b"\x00\x00"*16000);self.assertFalse(s.active)
        self.feed(s,tone(.4,noise=300),rf=False);self.assertFalse(s.active)
        self.feed(s,tone(.4,noise=300),rf=False);self.assertFalse(s.active)
        self.feed(s,tone(1,noise=200));self.assertTrue(s.active)
        self.assertTrue(s.snapshot[5]);steady=s.snapshot[4]
        self.feed(s,tone(2,noise=200,mod=True));self.assertTrue(s.active)
        # Envelope changes on AM-like speech proxy but does not mute carrier.
        self.assertGreater(s.snapshot[4],steady*2)
        s.feed(s.next_index+1000,tone(.01,noise=100),True,lambda *x:None)
        self.assertFalse(s.active)
    def test_gain_invariant_noise_and_tone(self):
        def scaled(pcm,gain):
            return b"".join(struct.pack("<h",round(v[0]*gain)) for v in struct.iter_unpack("<h",pcm))
        noise=tone(.5,amp=8000,freq=4500,noise=2500)
        voice=tone(.5,amp=6000,noise=400,mod=True)
        for gain in (.125,.25,.5,1.0):
            st=Stream(self.lib)
            self.feed(st,scaled(noise,gain));self.assertFalse(st.active)
            self.feed(st,scaled(voice,gain));self.assertTrue(st.active)
            self.feed(st,scaled(noise,gain));self.assertFalse(st.active)
        # Voice at startup, with no preceding quiet measurement.
        st=Stream(self.lib);self.feed(st,scaled(voice,.125));self.assertTrue(st.active)
    def test_dc_and_quantization_not_evidence(self):
        st=Stream(self.lib)
        for data in (struct.pack("<h",5000)*16000, (b"\x00\x00\x01\x00")*8000):
            self.feed(st,data);self.assertFalse(st.active)
        for freq,expected in ((1000,True),(4500,False)):
            pcm=tone(.6,amp=1500,freq=freq,noise=100)
            offset=b"".join(struct.pack("<h",v[0]+25000) for v in struct.iter_unpack("<h",pcm))
            st=Stream(self.lib);self.feed(st,offset);self.assertEqual(st.active,expected)
    def test_chunking_invariant(self):
        data=tone(.5,freq=4500,noise=100)+tone(.5,noise=100)+tone(.5,freq=4500,noise=100)
        outputs=[]
        for step in (1,73,160,301,16000):
            s=Stream(self.lib);rows=self.feed(s,data,step=step)
            states=b"".join(bytes([int(a)])*(len(p)//2) for _,p,a in rows)
            outputs.append((states,s.snapshot))
        self.assertTrue(all(x==outputs[0] for x in outputs))
    def test_batched_rf_metric_windows_exact(self):
        data=tone(.6,noise=100)+tone(.2,freq=4500,noise=300)+tone(.4,noise=100)
        n=len(data)//2;baseline=Stream(self.lib);batched=Stream(self.lib)
        a=[];b=[]
        def output(rows):return lambda at,p,active:rows.append((at,p,active))
        # Invalid intermediate metric must never vanish behind a subsequent
        # valid one in the same 40ms callback. Also omit a metric outright.
        for start in range(0,n,640):
            for i in range(start,min(start+640,n),160):
                valid=i//160 not in (7,14,15,37,43,78)
                baseline.feed(i,data[2*i:2*(i+160)],valid,output(a))
                if i//160!=37:batched.remember_rf(i+160,valid)
            batched.feed_confirmed(start,data[2*start:2*(start+640)],output(b))
        def normalized(rows):
            return (b"".join(p for _,p,_ in rows),b"".join(bytes([int(active)])*(len(p)//2) for _,p,active in rows))
        self.assertEqual(normalized(a),normalized(b))
        self.assertEqual(baseline.snapshot,batched.snapshot)
        self.assertLess(len(b),len(a)//2)

    def test_receiver_settings_route_independence_and_startup(self):
        req=factory_request(standard_capacity=30);cfg=build(req,allow_extended_tuning=True,standard_capacity=30)
        with tempfile.TemporaryDirectory() as d:
            gate=FMSquelch(cfg,Path(d)/"sql.json",LIB)
            freq,ch=next(iter(gate.voice.items()));other=next(c for c in gate.voice.values() if c!=ch)
            self.assertEqual(len(gate.voice),24);self.assertEqual(gate.settings()["mode"],MODE)
            self.assertTrue(gate.settings()["voice"][str(freq)]["ready"])
            old=Path(d)/"sql.json";old.write_text('{"global":0,"override_hz":{}}')
            restored=FMSquelch(cfg,old,LIB)
            self.assertTrue(restored.settings()["automatic"])
            for change in ({"global":5},{"global":0},{"frequency_hz":freq,"override":0}):
                with self.assertRaises(ValueError):restored.settings(change)
            self.assertEqual(old.read_text(),'{"global":0,"override_hz":{}}')
            for i in range(10):
                gate.metric(ch,(499+i*500)*256,100,16);gate.pcm(ch,i*160,tone(.01,freq=1000,noise=100),False,lambda *x:None)
                gate.metric(other,(499+i*500)*256,100,16);gate.pcm(other,i*160,tone(.01,freq=4500,noise=100),True,lambda *x:None)
            self.assertTrue(gate.streams[ch].active);self.assertFalse(gate.streams[other].active)
            digit=next(i for i,r in enumerate(cfg["routes"]) if r["kind"]=="digital")
            self.assertIsNone(gate.metric(digit,0,100,16))
            svc=ReceiverService(ReceiverLog(Path(d)/"db",16000000),req,standard_capacity=30,
                 fm_squelch=True,fm_sql_library=LIB)
            svc.audio.startup_mute_samples=32000
            svc.state="adapter_connected"
            block=tone(.01)
            for i in range(200):
                f=(499+i*500)*256
                svc.ingest_metric(ch,f,100,100,16)
                svc.ingest_pcm(ch,i*160,block,True)
            self.assertIsNone(svc.audio.states[ch].event_id)
            svc.ingest_metric(ch,(499+200*500)*256,100,100,16)
            svc.ingest_pcm(ch,32000,block,True)
            self.assertIsNotNone(svc.audio.states[ch].event_id)
            m=svc.metric_snapshot()[freq];self.assertEqual(m["bench_sql_state"],MODE)
            self.assertTrue(m["effective_rx_active"])
    def test_future_envelope_policy_can_suppress_archive_not_live(self):
        req=factory_request(standard_capacity=30);cfg=build(req,allow_extended_tuning=True,standard_capacity=30)
        with tempfile.TemporaryDirectory() as d:
            svc=ReceiverService(ReceiverLog(Path(d)/"db",16000000),req,standard_capacity=30,
                 fm_squelch=True,fm_sql_library=LIB)
            calls=[]
            svc.bench_gate.archive_policy=lambda ch,features:calls.append((ch,features)) or False
            ch=next(iter(svc.bench_gate.streams));freq=cfg["routes"][ch]["frequency_hz"]
            pcm=tone(.01,noise=100)
            for i in range(50):
                svc.ingest_metric(ch,(499+i*500)*256,1000,100,16)
                svc.ingest_pcm(ch,i*160,pcm,True)
            self.assertTrue(calls)
            self.assertTrue(svc.bench_gate.streams[ch].active)
            self.assertIsNone(svc.audio.states[ch].event_id)
            _,blocks=svc.live.read(0,0)
            self.assertTrue(any(f==freq and active for _,f,_,active,*_ in blocks))
            svc.bench_gate.archive_policy=None
            svc.ingest_metric(ch,(499+50*500)*256,1000,100,16)
            svc.ingest_pcm(ch,50*160,pcm,True)
            self.assertIsNotNone(svc.audio.states[ch].event_id)
