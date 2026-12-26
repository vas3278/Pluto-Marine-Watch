"""Settling mute applies only on real receiver epochs, never to the IQ path."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from pmw.audio_events import AudioEvents
from pmw.receiver_log import ReceiverLog
from pmw.receiver_service import ReceiverService
from pmw.plan_builder import factory_request
from protocol.framing import decode

def pcm(*samples):return b"".join(x.to_bytes(2,"little",signed=True) for x in samples)

class StartupVoiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.log=ReceiverLog(Path(self.temp.name)/"ring",1000000)
    def rows(self):return [decode(x) for _,x in self.log.read()]
    def test_exact_two_seconds_all_routes_and_no_preroll_or_live_leak(self):
        live=[]
        class Live:
            def publish(self,*a):live.append(a)
        a=AudioEvents(self.log,"dev","epoch",{i:156000000+i*25000 for i in range(24)},live=Live(),preroll_samples=16000)
        a.startup_mute_samples=32000
        # All channels open concurrently during acquisition. Per-channel
        # sample index; starting offset is arbitrary, not assumed zero.
        for ch in range(24):
            a.ingest(ch,1000,b"",True)
            a.ingest(ch,1000,pcm(99)*31999,True)
        self.assertEqual(self.rows(),[])
        self.assertEqual(live,[])
        self.assertEqual(a.startup_status(),dict(duration_ms=2000,pending_channels=24,muted_pcm_samples=24*31999))
        a.ingest(0,32999,pcm(99,7,8),True)
        a.ingest(0,33002,pcm(0),False)
        rows=self.rows()
        self.assertEqual([x[0]["type"] for x in rows],["EVENT_START","AUDIO","EVENT_END"])
        self.assertEqual(rows[0][0]["monotonic_sample_index"],33000)
        self.assertEqual(rows[0][0]["preroll_samples"],0)
        self.assertEqual(rows[1][1],pcm(7,8))
        self.assertEqual(live[0],(156000000,pcm(7,8),True))
        self.assertEqual(a.startup_status()["pending_channels"],23)
        # Another channel stays muted, then ordinary closed PCM becomes pre-roll.
        a.ingest(1,32999,pcm(99,5),False)
        a.ingest(1,33001,pcm(6),True)
        a.ingest(1,33002,b"",False)
        r=[x for x in self.rows() if x[0]["channel"]==1]
        self.assertEqual(r[0][0]["preroll_samples"],1)
        self.assertEqual(r[1][1],pcm(5,6))
    def test_physical_service_mask_metrics_and_leave_iq_unmuted(self):
        s=ReceiverService(self.log,factory_request(standard_capacity=30),standard_capacity=30,native_dma_path=None,native_reader_path=None)
        s.prepare_ingest("dma_pages",is_dma_device=True,dma_reader="sync")
        self.addCleanup(s.close_prepared_ingest)
        ch=next(iter(s.audio.frequencies));f=s.audio.frequencies[ch]
        s.ingest_metric(ch,499*256,100,10,17)
        s.ingest_iq_count(999)
        s.ingest_pcm(ch,0,pcm(3)*31999,True)
        self.assertFalse(s.metric_snapshot()[f]["effective_rx_active"])
        self.assertTrue(s.metric_snapshot()[f]["rx_active"])
        self.assertEqual(s.snapshot()["digital_iq_samples"],999)
        self.assertEqual(self.rows(),[])
        s.ingest_pcm(ch,31999,pcm(3,4),True)
        s.ingest_metric(ch,99999*256,100,10,17)
        self.assertTrue(s.metric_snapshot()[f].get("effective_rx_active",s.metric_snapshot()[f]["rx_active"]))
        s.audio.close()
        self.assertEqual([p for h,p in self.rows() if h["type"]=="AUDIO"],[pcm(4)])
    def test_replay_unmodified(self):
        s=ReceiverService(self.log,factory_request(standard_capacity=30),standard_capacity=30,native_dma_path=None,native_reader_path=None)
        s.prepare_ingest("dma_pages",is_dma_device=False,dma_reader="sync")
        self.addCleanup(s.close_prepared_ingest)
        self.assertEqual(s.snapshot()["startup_voice"]["duration_ms"],0)
        s.ingest_pcm(next(iter(s.audio.frequencies)),0,pcm(7),True)
        s.audio.close()
        self.assertEqual([p for h,p in self.rows() if h["type"]=="AUDIO"],[pcm(7)])

@unittest.skipUnless(__import__("sys").platform=="linux","Linux-only administration")
class RestoreSqlTests(unittest.TestCase):
    def test_normal_start_restores_saved_calibration(self):
        from pmw.admin_service import Admin
        with tempfile.TemporaryDirectory() as d:
            floors=Path(d)/"floors";floors.write_text("{}")
            commands=[]
            def run(x):
                commands.append(x);return 0,"ok"
            a=Admin(run=run,health=lambda:dict(radio="adapter_connected",squelch={"enabled":True},ais_requested=False),recovery_path=None)
            a.action={"state":"running"}
            with patch("pmw.admin_service.FLOORS",floors):
                a._execute_locked("start")
            self.assertEqual(commands,["validate","start_calibrated"])
            self.assertEqual(a.action["state"],"success")
    def test_invalid_saved_calibration_does_not_silently_switch_to_raw(self):
        from pmw.admin_service import Admin
        with tempfile.TemporaryDirectory() as d:
            floors=Path(d)/"floors";floors.write_text("{}")
            commands=[]
            def run(x):
                commands.append(x);return 1,"invalid"
            a=Admin(run=run,health=lambda:None,recovery_path=None)
            a.action={"state":"running"}
            with patch("pmw.admin_service.FLOORS",floors):
                a._execute_locked("start")
            self.assertEqual(commands,["validate"])
            self.assertEqual(a.action["state"],"error")
