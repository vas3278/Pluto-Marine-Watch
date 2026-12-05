import json
import unittest
from pathlib import Path
from pmw.channel_plan import compile_plan

class ChannelPlanTest(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((Path(__file__).resolve().parents[1] / "config/marine_channels_candidate.json").read_text())

    def test_candidate_requires_opt_in(self):
        with self.assertRaises(ValueError):
            compile_plan(self.plan)

    def test_mask(self):
        result = compile_plan(self.plan, allow_candidate=True)
        mask = bytes.fromhex(result["mask_hex"])
        self.assertEqual(len(mask), 64)
        self.assertEqual(sum(bin(b).count("1") for b in mask), len(self.plan["channels"]))
        for route in result["routes"]:
            b = route["fft_bin"]
            self.assertTrue(mask[b//8] & (1 << (b%8)))
        self.assertEqual(next(r["fft_bin"] for r in result["routes"] if r["frequency_hz"] == 156800000), 423)

    def test_duplicate(self):
        self.plan["channels"].append(self.plan["channels"][0])
        with self.assertRaises(ValueError):
            compile_plan(self.plan, allow_candidate=True)

    def test_off_grid(self):
        self.plan["channels"][0]["frequency_hz"] += 12500
        with self.assertRaises(ValueError):
            compile_plan(self.plan, allow_candidate=True)
