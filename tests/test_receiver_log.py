import tempfile
import unittest
from pathlib import Path
from pmw.receiver_log import ReceiverLog, CursorExpired
from protocol.framing import decode

class ReceiverLogTest(unittest.TestCase):
    def test_ring_restart_and_channel(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"receiver.sqlite"
            log=ReceiverLog(path,1000)
            for k in range(20):
                log.append(dict(event_id=str(k),frequency_hz=156800000 if k%2 else 156525000,type="AUDIO"),b"x"*100)
            bounds=log.bounds()
            self.assertGreater(bounds["floor"],0)
            self.assertLessEqual(bounds["used_bytes"],1000)
            self.assertEqual(bounds["latest"],20)
            with self.assertRaises(CursorExpired):
                log.read(0)
            rows=log.read(bounds["floor"])
            self.assertEqual([c for c,_ in rows],list(range(bounds["floor"]+1,21)))
            self.assertEqual(sum(len(frame) for _,frame in rows),bounds["used_bytes"])
            for c,frame in rows:
                h,p=decode(frame)
                self.assertEqual(h["cursor"],c)
                self.assertEqual(p,b"x"*100)
            log=ReceiverLog(path,1000)
            self.assertEqual(log.bounds(),bounds)
            self.assertEqual(log.append(dict(event_id="new",frequency_hz=156800000,type="AUDIO"),b"new"),21)
            self.assertTrue(all(h["frequency_hz"]==156800000 for h in log.channel_log(156800000)))

    def test_failed_append_is_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"log.sqlite",500)
            log.append(dict(event_id="a",frequency_hz=156800000),b"ok")
            before=log.bounds()
            with self.assertRaises(ValueError):
                log.append(dict(event_id="b",frequency_hz=156800000),b"x"*1000)
            self.assertEqual(log.bounds(),before)

    def test_storage_reserve_guard(self):
        from unittest.mock import patch
        from collections import namedtuple
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring.sqlite",100000,physical_limit=2*1024*1024,reserve_bytes=1024)
            before=log.bounds()
            usage=namedtuple("Usage","total used free")
            with patch("pmw.receiver_log.shutil.disk_usage",return_value=usage(10000,9999,1)):
                self.assertTrue(log.storage()["pressure"])
                with self.assertRaises(OSError):
                    log.append(dict(event_id="a",frequency_hz=156800000),b"audio")
            self.assertEqual(log.bounds(),before)
            log.append(dict(event_id="a",frequency_hz=156800000),b"audio")
            self.assertGreater(log.storage()["total_bytes"],0)

    def test_resource_snapshot(self):
        from pmw.resource_monitor import ResourceMonitor
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring.sqlite",100000)
            monitor=ResourceMonitor(log,interval=0)
            first=monitor.snapshot()
            self.assertIsNone(first["process_cpu_percent"])
            log.append(dict(event_id="a",frequency_hz=156800000),b"audio")
            second=monitor.snapshot()
            self.assertGreaterEqual(second["process_cpu_percent"],0)
            self.assertGreater(second["archive_records_per_second"],0)
            self.assertEqual(second["archive"]["latest"],1)

if __name__=="__main__":
    unittest.main()
