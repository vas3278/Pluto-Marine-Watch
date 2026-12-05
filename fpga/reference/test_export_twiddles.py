import tempfile
import unittest
from pathlib import Path
from export_twiddles import export_twiddles
from fixed_pfb import FixedFFT

class TwiddleExportTest(unittest.TestCase):
    def test_all_stages(self):
        for n in (256,512):
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/"twiddle.mem"
                export_twiddles(p,n)
                words=[int(s,16) for s in p.read_text().splitlines()]
                self.assertEqual(len(words),n//2)
                for m,r,i in FixedFFT(n).stages:
                    for k,(a,b) in enumerate(zip(r,i)):
                        self.assertEqual(words[k*(n//m)],((int(a)&0x3ffff)<<18)|(int(b)&0x3ffff))
