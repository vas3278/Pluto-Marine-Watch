import tempfile
import unittest
from pathlib import Path
import numpy as np
from export_fir import export
from fixed_pfb import FixedPFB

class ExportFIRTest(unittest.TestCase):
    def test_rom_roundtrip(self):
        for bins in (256,512):
            with tempfile.TemporaryDirectory() as d:
                m=export(d,bins)
                values=[int(s,16) for s in (Path(d)/"fir.mem").read_text().splitlines()]
                signed=[v if v<32768 else v-65536 for v in values]
                ref=FixedPFB(bins,compact=(bins==256))
                np.testing.assert_array_equal(signed,ref.h)
                self.assertEqual(m["gain"],ref.gain)
                self.assertEqual(m["phase_shift"],ref.phase_shift)
