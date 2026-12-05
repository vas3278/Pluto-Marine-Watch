import unittest
import numpy as np
from fixed_pfb import FixedPFB

class CompactTest(unittest.TestCase):
    def test_tone_and_chunking(self):
        x=.4*np.exp(2j*np.pi*7*np.arange(8192)/256)
        a=FixedPFB(256,compact=True)
        b=FixedPFB(256,compact=True)
        t,y=a.push(x)
        chunks=[b.push(c) for c in np.array_split(x,9)]
        np.testing.assert_array_equal(t,np.concatenate([c[0] for c in chunks]))
        np.testing.assert_array_equal(y,np.concatenate([c[1] for c in chunks]))
        self.assertTrue(np.all(np.argmax(abs(y),axis=1)==7))
        self.assertLess(np.max(abs(y[:,7]-.4)),.005)
        self.assertEqual(a.fft.saturations,0)
