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
    def test_release_holds_word_pauses_and_marks_only_contiguous_noise(self):
        speech=tone(.6,noise=200,mod=True)
        noise=tone(.3,freq=4500,amp=10000,noise=200)
        for step in (160,640,73):
            st=Stream(self.lib);marks=[];rows=[]
            data=speech+noise+speech+noise+speech+noise*3
            for at in range(0,len(data)//2,step):
                st.feed(at,data[2*at:2*(at+step)],True,lambda i,p,a:rows.append((i,p,a)),
                        lambda i,n:marks.append((i,n)))
            self.assertEqual(b"".join(p for _,p,_ in rows),data)
            self.assertEqual((st.opens,st.close_noise,st.close_invalid),(1,1,0))
            self.assertEqual(len(marks),1)
            close,trim=marks[0]
            self.assertGreaterEqual(close,len(speech+noise+speech+noise+speech)//2+9440)
            self.assertEqual(trim,7680)
            self.assertFalse(st.active)
        # Invalid real RF must still fail closed immediately, without a trim hint.
        st=Stream(self.lib);self.feed(st,speech);marks=[]
        st.feed(st.next_index,noise[:320],False,lambda *x:None,lambda *x:marks.append(x))
        self.assertFalse(st.active);self.assertEqual(st.close_invalid,1);self.assertEqual(marks,[])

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
            self.feed(st,scaled(noise,gain)*2);self.assertFalse(st.active)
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
    def test_batch_audio_archive_trim_and_raw_pcm_preserved(self):
        import io,wave
        from pmw.audio_events import AudioEvents
        from pmw.local_archive import LocalArchive
        from pmw.audio_archive import inspect_event,presentation_pcm
        req=factory_request(standard_capacity=30);cfg=build(req,allow_extended_tuning=True,standard_capacity=30)
        speech=tone(.6,noise=200,mod=True);noise=tone(.3,freq=4500,amp=10000,noise=200)
        data=speech+noise+speech+noise*3
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"db",16000000);gate=FMSquelch(cfg,library=LIB)
            gate.native_batch_samples=640
            freq,ch=next(iter(gate.voice.items()));audio=AudioEvents(log,"rx","boot",{ch:freq},preroll_samples=1600,chunk_samples=3200)
            audio.playback_trim_max_samples=7680
            for at in range(0,len(data)//2,640):
                end=min(at+640,len(data)//2)
                for i in range(at,end,160):gate.streams[ch].remember_rf(i+160,True)
                gate.pcm(ch,at,data[2*at:2*end],False,audio.ingest)
            ids=log.recent_event_ids(None,50);self.assertEqual(len(ids),1)
            s,pcm=inspect_event(log.event_records(ids[0]),True)
            self.assertEqual(s["status"],"complete");self.assertEqual(s["playback_trim_tail_samples"],7680)
            self.assertEqual(pcm,data[2*s["start_sample"]:2*(s["start_sample"]+len(pcm)//2)])
            presented=presentation_pcm(pcm,s);self.assertEqual(len(presented),len(pcm)-15360)
            self.assertEqual(presented[256:-256],pcm[256:len(pcm)-15360-256])
            archive=LocalArchive(log,"rx",cfg["routes"])
            with wave.open(io.BytesIO(archive.audio(ids[0])),"rb") as w:self.assertEqual(w.readframes(w.getnframes()),pcm)
            with wave.open(io.BytesIO(archive.audio(ids[0],presentation=True)),"rb") as w:self.assertEqual(w.readframes(w.getnframes()),presented)
            after=0;parts=[]
            while True:
                part=archive.playback(ids[0],after);parts.append(bytes.fromhex(part["pcm_hex"]))
                self.assertEqual(part["summary"]["playback_trim_max_samples"],7680)
                if part["state"]=="end":break
                self.assertGreater(part["next"],after);after=part["next"]
            self.assertEqual(part["summary"]["playback_trim_tail_samples"],7680)
            self.assertEqual(b"".join(parts),pcm)
            self.assertEqual(gate.health_summary()["closes_noise"],1)
            self.assertEqual(gate.enrich_metric(ch)["sql_last_close_reason"],"noise")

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
