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

if __name__=="__main__":
    unittest.main()
