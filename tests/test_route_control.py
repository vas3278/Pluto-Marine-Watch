from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from pmw.plan_builder import build
from pmw.route_control import payload,stage

class RouteControlTest(unittest.TestCase):
    def test_dense_mapping_with_fft_wrap_and_kind(self):
        cfg=build(dict(lo_hz=433025000,channels=[
            dict(frequency_hz=433000000,mode="IQ"),
            dict(frequency_hz=433050000,mode="NFM")]))
        self.assertEqual([r["fft_bin"] for r in cfg["routes"]],[1,511])
        self.assertEqual(payload(cfg),b"1 1023\n")
        with TemporaryDirectory() as t:
            path=Path(t)/"routes"
            stage(path,cfg)
            self.assertEqual(path.read_bytes(),b"1 1023\n")
        for key,value in (("route_id",2),("fft_bin",512),("kind","unexpected")):
            corrupt=deepcopy(cfg)
            corrupt["routes"][0][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                payload(corrupt)
        cfg=build(dict(channels=[dict(frequency_hz=433000000,mode="IQ")]),"compact")
        with self.assertRaises(ValueError):
            payload(cfg)
