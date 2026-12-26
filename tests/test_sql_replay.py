"""Offline noise discriminator evidence helper; synthetic test, not RF acceptance."""
import unittest
try:
    import numpy as np
    from tools.pmw_sql_replay import iq_pcm, summary
except ImportError:
    np=None

@unittest.skipIf(np is None,"offline numpy/scipy dependencies")
class SQLReplay(unittest.TestCase):
    def pack(self, x):
        a=np.rint(np.column_stack((x.real,x.imag))).astype(np.int32)
        return np.stack((a&255,(a>>8)&255,(a>>16)&255),axis=2).astype(np.uint8).tobytes()
    def test_quieting_under_gain_and_modulation(self):
        r=np.random.default_rng(42);n=150000;fs=50000
        # Independent noise, same RNG realization in both scenarios.
        noise=1000*(r.normal(size=n)+1j*r.normal(size=n))
        t=np.arange(n)/fs;phase=3*np.sin(2*np.pi*1000*t)
        a=summary(iq_pcm(self.pack(noise)))["noise_4_5_khz_dbfs"]["median"]
        for gain in (1,10):
            b=summary(iq_pcm(self.pack(gain*(noise+20000*np.exp(1j*phase)))))["noise_4_5_khz_dbfs"]["median"]
            self.assertGreater(a-b,15)
        self.assertEqual(len(iq_pcm(self.pack(noise))),48000)
        with self.assertRaises(ValueError):iq_pcm(b"bad")
