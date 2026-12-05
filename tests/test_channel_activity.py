import tempfile
import unittest
from pathlib import Path
from pmw.receiver_log import ReceiverLog

class ChannelActivityTest(unittest.TestCase):
    def test_recency_survives_eviction_and_restart(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"rx.sqlite"
            log=ReceiverLog(p,300)
            a=156800000
            b=156300000
            def emit(f,kind,**extra):
                return log.append(dict(event_id=str(f),frequency_hz=f,type=kind,**extra))
            self.assertEqual(emit(a,"EVENT_START"),1)
            self.assertEqual(emit(b,"EVENT_START"),2)
            emit(a,"AUDIO")
            self.assertEqual(log.channel_activity()[a]["last_cursor"],1)
            emit(a,"EVENT_END")
            emit(b,"DATA",integrity_valid=False)
            self.assertEqual(log.channel_activity()[b]["last_cursor"],2)
            self.assertEqual(log.channel_activity()[a]["last_cursor"],4)
            self.assertGreater(log.bounds()["floor"],0)
            log=ReceiverLog(p,300)
            self.assertEqual(log.channel_activity()[b]["last_cursor"],2)
            emit(b,"DATA",integrity_valid=True)
            self.assertEqual(log.channel_activity()[b]["last_cursor"],6)

if __name__=="__main__":
    unittest.main()
