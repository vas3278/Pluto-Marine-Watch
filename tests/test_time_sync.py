import sys as _sys, unittest as _unittest
if _sys.platform != "linux":
    raise _unittest.SkipTest("Linux-only Pluto admin/SQLite gate")
import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from pmw.time_sync import TimeSync, anchor_read, utc_ms
from pmw.ais_targets import AISTargetStore
from pmw.nmea import Receiver
from pmw.admin_service import Admin
from pmw.manual_navigation import fix
from test_ais_rx_native import crc_x25
from test_nmea_orientation_data import sentence
from test_ais_targets import frame

# Synthetic CRC-protected fixtures; no recorded identities or payloads.
def time_frame(k,m,year,month,day,hour,minute,second):
    p=frame(168,k,m,fields=[(38,14,year),(52,4,month),(56,5,day),(61,5,hour),(66,6,minute),(72,6,second)])
    return (p+crc_x25(p).to_bytes(2,'little')).hex()
BAD=time_frame(4,1234567,2000,0,0,24,60,0)
OLD=time_frame(4,1234567,2025,9,9,0,0,20)
GOOD=time_frame(11,123456789,2026,12,23,20,7,34)
BOOT='a'*32
UTC=utc_ms(2026,12,23,20,7,34)
class Sync(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'anchor.json';self.now=1000
        self.sync=TimeSync(self.path,self.sample)
        self.store=AISTargetStore()
    def sample(self):return dict(clock_boot_id=BOOT,monotonic_ms=self.now)
    def feed_hex(self,raw):
        b=bytes.fromhex(raw)
        self.assertEqual(crc_x25(b[:-2]),int.from_bytes(b[-2:],'little'))
        with patch('pmw.time_sync.clock_sample',self.sample):
            self.store.accept(b[:-2],168,161975000)
        self.sync.observe(self.store.health())
    def make(self,ms,time,source='ais',mmsi='001234567',kind=4):
        return dict(clock_boot_id=BOOT,monotonic_ms=ms,utc_ms=time,source=source,mmsi=mmsi,message_type=kind)
    def test_time_payloads_and_explicit_choice(self):
        self.feed_hex(GOOD);self.assertIsNone(self.sync.snapshot()['anchor'])
        self.sync.arm(UTC)
        self.now=2000;self.feed_hex(BAD);self.assertTrue(self.sync.snapshot()['waiting'])
        self.now=3000;self.feed_hex(GOOD);a=self.sync.snapshot()['anchor']
        self.assertEqual(a['utc_ms'],UTC);self.assertEqual(a['message_type'],11)
        self.assertEqual(a['mmsi'],'123456789');self.assertEqual(a['count'],1)
        self.assertEqual(anchor_read(self.path,self.sample()),a)
        self.assertEqual(self.path.stat().st_mode&0o777,0o600)
        self.now=4000
        self.feed_hex(OLD);self.assertEqual(self.sync.snapshot()['anchor'],a)
        self.assertIn('расхождение',self.sync.snapshot()['warning'])
        self.assertFalse(self.store.targets()) # base/time frames never vessel targets
    def test_consistent_refine_duplicate_and_cancel(self):
        self.sync.arm(UTC);self.now=2000
        self.sync.observe({'ais_time_samples':[self.make(2000,UTC+1000)]})
        self.now=4000
        self.sync.observe({'ais_time_samples':[self.make(3000,UTC+2000),self.make(3200,UTC+2000),self.make(4000,UTC+3000)]})
        self.assertEqual(self.sync.snapshot()['anchor']['count'],3)
        self.sync.cancel();self.now=5000
        self.sync.observe({'ais_time_samples':[self.make(5000,UTC+4000)]})
        self.assertEqual(self.sync.snapshot()['anchor']['count'],3)
        self.assertEqual(TimeSync(self.path,self.sample).snapshot()['anchor']['count'],3)
        self.assertIsNone(anchor_read(self.path,dict(clock_boot_id='b'*32,monotonic_ms=5000)))
        self.sync.reset();self.assertFalse(self.path.exists());self.assertIsNone(self.sync.snapshot()['anchor'])
    def test_old_syntactic_date_explicit_warning(self):
        self.sync.arm(UTC);self.now=2000;self.feed_hex(OLD)
        self.assertEqual(self.sync.snapshot()['anchor']['utc_ms'],utc_ms(2025,9,9,0,0,20))
        self.assertIn('браузера',self.sync.snapshot()['warning'])
    def test_gps_priority_and_nmea(self):
        self.sync.arm(UTC);self.now=2000;self.feed_hex(GOOD)
        n=Receiver('udp://127.0.0.1:10110')
        self.now=3000
        with patch('pmw.time_sync.clock_sample',self.sample):
            n.feed(sentence('GPRMC,200735,A,6000.000,N,02900.000,E,0.0,,231226,,,A'))
        nav=fix(live=n.navigation_fix())
        self.sync.observe({'navigation_fix':nav,'ais_time_samples':[self.make(3000,UTC+1000)]})
        a=self.sync.snapshot()['anchor'];self.assertEqual(a['source'],'nmea')
        self.assertEqual(a['utc_ms'],UTC+1000)
        n.feed(sentence('GPRMC,200736,V,,,,,,,231226,,,N'));self.assertNotIn('utc_sample',fix(live=n.navigation_fix()))
    def test_admin_action_validation_no_controller(self):
        def forbidden(*args):raise AssertionError('unexpected controller call')
        a=Admin(run=forbidden,health=forbidden,recovery_path=None,time_sync=self.sync)
        self.assertTrue(a.submit({'action':'time_sync_ais','browser_utc_ms':UTC}))
        self.assertTrue(a.snapshot()['time_sync']['waiting'])
        self.assertTrue(a.submit({'action':'time_sync_cancel'}))
        self.assertFalse(a.snapshot()['time_sync']['armed'])
        for bad in (True,-1,1e15):
            with self.assertRaises(ValueError):a.submit({'action':'time_sync_ais','browser_utc_ms':bad})
        with self.assertRaises(ValueError):a.submit({'action':'time_sync_cancel','extra':1})
    def test_stale_and_wrong_boot_rejected(self):
        self.sync.arm();self.now=20000
        bad=self.make(2000,UTC);wrong=self.make(19000,UTC);wrong['clock_boot_id']='b'*32
        self.sync.observe({'ais_time_samples':[bad,wrong]})
        self.assertIsNone(self.sync.snapshot()['anchor'])
if __name__=='__main__':unittest.main()
