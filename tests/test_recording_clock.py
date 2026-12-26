import unittest
from unittest.mock import patch
from pmw.audio_events import AudioEvents
from pmw.audio_archive import inspect_event
from pmw.recording_clock import recording_stamp,recorded_fields
class RecordingClockTest(unittest.TestCase):
    def test_exact_preroll_and_legacy(self):
        class Log:
            def __init__(self):self.rows=[]
            def append(self,h,p):self.rows.append((h,p))
        for enabled in (False,True):
            log=Log();a=AudioEvents(log,'device','service-session',{0:156800000},preroll_samples=160)
            a.recording_clock_enabled=enabled
            with patch('pmw.recording_clock.clock_sample',return_value={'clock_boot_id':'a'*32,'monotonic_ms':12345}):
                a.ingest(0,0,bytes(320),False);a.ingest(0,160,bytes(320),True);a.close()
            h=log.rows[0][0];s,_=inspect_event(log.rows)
            self.assertIsNone(h['start_utc']);self.assertFalse(h['clock_synchronized'])
            self.assertEqual(s.get('recording_monotonic_ms'),12335 if enabled else None)
            self.assertEqual(s['boot_id'],'service-session')
            self.assertEqual(s.get('clock_boot_id'),'a'*32 if enabled else None)
    def test_invalid(self):
        with patch('pmw.recording_clock.clock_sample',return_value=None): self.assertEqual(recording_stamp(0),{})
        self.assertEqual(recorded_fields({'type':'AUDIO','clock_boot_id':'a'*32,'recording_clock':'approximate_ingest','recording_monotonic_ms':0}),{})
        for v in (True,-1,2**53):
            self.assertEqual(recorded_fields({'type':'EVENT_START','clock_boot_id':'a'*32,'recording_clock':'approximate_ingest','recording_monotonic_ms':v}),{})
if __name__=='__main__':unittest.main()
