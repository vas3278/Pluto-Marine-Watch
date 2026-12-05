import json
import unittest
from pathlib import Path
from pmw.rf_profiles import configure

class RFProfilesTest(unittest.TestCase):
    def test_profiles(self):
        plan = json.loads((Path(__file__).resolve().parents[1] / "config/marine_channels_candidate.json").read_text())
        for name, n in (("standard",512),("compact",256),("extended",1024)):
            with self.subTest(profile=name):
                result = configure(plan,name,allow_candidate=True)
                self.assertEqual(result["fft_size"],n)
                self.assertEqual(result["sample_rate_hz"]//result["hop"],50000)
                self.assertEqual(len(result["routes"]),len(plan["channels"]))
                self.assertEqual(len(bytes.fromhex(result["mask_hex"])),n//8)
                for r in result["routes"]:
                    k = r["fft_bin"]
                    if k >= n//2:
                        k -= n
                    self.assertEqual(result["lo_hz"]+25000*k,r["frequency_hz"])
        with self.assertRaises(ValueError):
            configure(plan)
