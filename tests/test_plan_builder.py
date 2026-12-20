import json
from pathlib import Path
import unittest
from pmw.plan_builder import build, factory_request

class PlanBuilderTest(unittest.TestCase):
    def test_marine(self):
        root=Path(__file__).resolve().parents[1]
        full=json.loads((root/"config/marine_default.json").read_text())
        self.assertEqual(len(full["channels"]),93)
        self.assertEqual(factory_request("compact"),full)
        result=build(factory_request(),allow_extended_tuning=True)
        self.assertEqual((result["channels"],result["voice_channels"],result["digital_channels"]),(36,30,6))
        self.assertEqual((result["hardware_channels"],result["hardware_iq_channels"]),(36,36))
        self.assertEqual(result["lo_hz"],159025000)
        self.assertEqual((result["fft_size"],result["sample_rate_hz"],result["metrics"]["frame_cycles"]),
                         (512,12_800_000,2000))
        self.assertFalse(result["activation_ready"])
        self.assertFalse(result["hardware_approved"])
        self.assertEqual(len(result["plan_id"]),64)
        self.assertEqual(result["metrics"]["payload_bytes_s"],30*40000+6*325000+36*3200)
        channels={x["channel"] for x in result["routes"]}
        self.assertTrue({"16","70","13","AIS1","AIS2"}<=channels)
        with self.assertRaisesRegex(ValueError,"at most 36"): build(full,allow_extended_tuning=True)
        with self.assertRaisesRegex(ValueError,"RF tuning"): build(factory_request())

    def test_grid_and_sparse(self):
        req=dict(grids=[dict(start_hz=433000000,step_hz=25000,count=35)],channels=[dict(frequency_hz=436000000,mode="IQ")])
        r=build(req)
        self.assertEqual((r["channels"],r["voice_channels"],r["digital_channels"]),(36,35,1))
        self.assertEqual(r,build(req))
        self.assertEqual([x["route_id"] for x in r["routes"]],list(range(36)))

    def test_all_digital_and_all_voice(self):
        for profile,count in (("standard",36),("compact",96)):
            for mode,d in (("IQ",count),("NFM",0)):
                r=build(dict(grids=[dict(start_hz=433000000,step_hz=25000,count=count,mode=mode)]),profile)
                self.assertEqual(r["digital_channels"],d)

    def test_reject(self):
        for req in (dict(grids=[dict(start_hz=433000000,step_hz=25000,count=37)]),
                    dict(grids=[dict(start_hz=433000000,step_hz=25000,count=97)]),
                    dict(grids=[dict(start_hz=433000000,step_hz=12500,count=2)]),
                    dict(grids=[dict(start_hz=433000000,step_hz=25000000,count=2)]),
                    dict(channels=[dict(frequency_hz=433000000,mode="WFM")]),
                    dict(channels=[dict(frequency_hz=433000000,mode="IQ")]*2)):
            with self.subTest(req=req),self.assertRaises(ValueError): build(req)
