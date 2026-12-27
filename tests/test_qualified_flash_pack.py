"""Qualification binding never derives physical approval from an offline build."""
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'firmware/ram_overlay'))
from pack_qualified_flash import qualification_for

class QualifiedFlash(unittest.TestCase):
    def setUp(self):
        self.info={'zip_sha256':'a'*64,'manifest':{'runtime_revision':'b'*40,'dfu_sha256':'c'*64}}
        self.q=dict(runtime_revision='b'*40,dfu_sha256='c'*64,ram_zip_sha256='a'*64,operator_approved=True,physical_ram_checked=True,duration_seconds=600,accepted_known_issues=[],evidence_note='synthetic unit test only',checks={x:True for x in ('boot','dma','voice_archive','ais','usb','plan_activation','arm_channel_toggle')})
    def test_exact(self):self.assertEqual(qualification_for(self.info,self.q),self.q)
    def test_reject_incomplete_or_wrong(self):
        variants=[dict(operator_approved=False),dict(physical_ram_checked=False),dict(duration_seconds=599),dict(runtime_revision='d'*40),dict(ram_zip_sha256='e'*64),dict(dfu_sha256='f'*64),dict(checks={}),dict(checks=self.q['checks']|dict(plan_activation=False)),dict(accepted_known_issues=None),dict(evidence_note='')]
        for change in variants:
            with self.subTest(change=change),self.assertRaises(ValueError):qualification_for(self.info,self.q|change)
if __name__=='__main__':unittest.main()
