import json
from pathlib import Path
import unittest
from pmw.plan_builder import build

class PlanBuilderTest(unittest.TestCase):
    def test_marine(self):
        plan=json.loads((Path(__file__).resolve().parents[1]/"config/marine_channels_candidate.json").read_text())
        for profile in ("standard","compact"):
            result=build(plan,profile,allow_extended_tuning=True)
            self.assertEqual((result["channels"],result["voice_channels"],result["digital_channels"]),(93,87,6))
            self.assertEqual(result["lo_hz"],159025000)
            self.assertFalse(result["activation_ready"])
            self.assertEqual(len(result["plan_id"]),64)
            self.assertEqual(result["metrics"]["payload_bytes_s"],87*40000+6*325000+93*3200)
        with self.assertRaises(ValueError): build(plan)
    def test_grid_and_sparse(self):
        req=dict(grids=[dict(start_hz=433000000,step_hz=25000,count=95)],channels=[dict(frequency_hz=436000000,mode="IQ")])
        r=build(req)
        self.assertEqual((r["channels"],r["voice_channels"],r["digital_channels"]),(96,95,1))
        self.assertEqual(r,build(req))
        self.assertEqual([x["route_id"] for x in r["routes"]],list(range(96)))
    def test_all_digital_and_all_voice(self):
        for mode,d in (("IQ",96),("NFM",0)):
            r=build(dict(grids=[dict(start_hz=433000000,step_hz=25000,count=96,mode=mode)]))
            self.assertEqual(r["digital_channels"],d)
    def test_reject(self):
        for req in (dict(grids=[dict(start_hz=433000000,step_hz=25000,count=97)]),
                    dict(grids=[dict(start_hz=433000000,step_hz=12500,count=2)]),
                    dict(grids=[dict(start_hz=433000000,step_hz=25000000,count=2)]),
                    dict(channels=[dict(frequency_hz=433000000,mode="WFM")]),
                    dict(channels=[dict(frequency_hz=433000000,mode="IQ")]*2)):
            with self.subTest(req=req),self.assertRaises(ValueError): build(req)
