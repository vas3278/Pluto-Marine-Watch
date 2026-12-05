import unittest
import numpy as np
from scipy.signal import firwin
from channel_filter import ChannelFilter
from near_far import signal,recover
from filter_design import FS,primary_coefficients,quantize

class NearFarTests(unittest.TestCase):
    def test_filter_streaming(self):
        rng=np.random.default_rng(42)
        x=rng.standard_normal(1024)+1j*rng.standard_normal(1024)
        p=ChannelFilter("narrow")
        a=p.push(x)
        p=ChannelFilter("narrow")
        b=np.concatenate([p.push(c) for c in np.array_split(x,13)])
        np.testing.assert_allclose(a,b,atol=1e-12)

    def test_wide_neighbor(self):
        x=signal(25000,3000,40)
        a=recover(x,firwin(8192,10000,fs=FS),"wide")
        b=recover(x,primary_coefficients(),"wide")
        self.assertGreater(a["tone_to_residual_db"],65)
        self.assertGreater(b["tone_to_residual_db"],90)
        self.assertGreater(b["tone_to_residual_db"]-a["tone_to_residual_db"],20)

    def test_narrow_neighbor(self):
        x=signal(12500,1500,40)
        h=primary_coefficients()
        a=recover(x,h,"wide")
        b=recover(x,h,"narrow")
        self.assertLess(a["tone_to_residual_db"],0)
        self.assertGreater(b["tone_to_residual_db"],35)
        self.assertAlmostEqual(b["tone_rms"],.212,places=2)

    def test_adc_model(self):
        q,g=quantize(primary_coefficients(),16)
        m=recover(signal(25000,3000,40,True),q/g,"wide")
        self.assertGreater(m["tone_to_residual_db"],48)
        m=recover(signal(12500,1500,40,True),q/g,"narrow")
        self.assertGreater(m["tone_to_residual_db"],35)
