import unittest
import numpy as np
from streaming import PFB, DDC
from pfb import analyze
from fm import FM
from signals import nfm, noise

class StreamingTests(unittest.TestCase):
    def test_pfb_chunk_equivalence(self):
        x = nfm(12800000,32768,250000)+noise(32768,.01)
        f,t,y = analyze(x)
        p = PFB()
        chunks = [p.push(a) for a in np.array_split(x,37)]
        np.testing.assert_array_equal(np.concatenate([a[0] for a in chunks]),t)
        np.testing.assert_allclose(np.concatenate([a[1] for a in chunks]),y,atol=1e-12)
        self.assertLess(len(p.buffer),p.length)

    def test_shifted_grid(self):
        n = np.arange(16384)
        p = PFB(shift=12500)
        t,y = p.push(np.exp(2j*np.pi*37500*n/12800000))
        self.assertAlmostEqual(p.frequencies[1],37500)
        np.testing.assert_allclose(y[:,1],1,atol=1e-10)

    def test_ddc_chunks(self):
        x = nfm(200000,12000,25000)
        a = DDC(200000,25000,4,257)
        t,y = a.push(x)
        b = DDC(200000,25000,4,257)
        chunks = [b.push(c) for c in np.array_split(x,19)]
        np.testing.assert_array_equal(np.concatenate([c[0] for c in chunks]),t)
        np.testing.assert_allclose(np.concatenate([c[1] for c in chunks]),y,atol=1e-12)

    def test_fm(self):
        fs=50000
        x=nfm(fs,10000,deviation=3000)
        y=FM(fs,5000).push(x)
        fm=FM(fs,5000)
        np.testing.assert_allclose(np.concatenate([fm.push(c) for c in np.array_split(x,23)]),y,atol=1e-12)
        t=np.arange(len(y))/fs
        expected=.6*np.cos(2*np.pi*1000*(t-64.5/fs))
        self.assertLess(np.sqrt(np.mean((y[500:]-expected[500:])**2)),.01)

    def test_empty(self):
        self.assertEqual(PFB().push([])[1].shape,(0,512))
        self.assertEqual(len(FM().push([])),0)
        self.assertEqual(len(DDC(200000,25000,4,257).push([])[1]),0)
