import unittest
import numpy as np
from hybrid import HybridBank, FS, LO, TAPS, HOP

class HybridTests(unittest.TestCase):
    def test_full_grid(self):
        freqs=list(range(156000000,162050001,12500))
        bank=HybridBank(freqs)
        self.assertEqual(len(bank.frequencies),485)
        self.assertEqual(bank.routes.count("dense"),485)
        self.assertEqual(bank.routes.count("ddc"),0)
        n=np.arange(TAPS+HOP)
        # Each frequency is injected independently, every configured route stays active.
        for j,f in enumerate(freqs):
            bank.reset()
            t,y=bank.push(np.exp(2j*np.pi*(f-LO)*n/FS))
            np.testing.assert_allclose(y[:,j],1,atol=2e-10)
            self.assertTrue(np.all(np.isfinite(y)))
        self.assertEqual(y.shape,(2,485))

    def test_ddc_and_shift_agree(self):
        freqs=[LO+12500,LO-12500]
        n=np.arange(TAPS+5*HOP)
        x=np.exp(2j*np.pi*12500*n/FS)+.1*np.exp(-2j*np.pi*12500*n/FS)
        a=HybridBank(freqs,"ddc")
        b=HybridBank(freqs,"dual")
        t,u=a.push(x)
        s,v=b.push(x)
        np.testing.assert_array_equal(t,s)
        np.testing.assert_allclose(u,v,atol=1e-10)
        self.assertEqual(HybridBank(freqs[:1]).routes,("ddc",))

    def test_chunks_and_non_grid(self):
        freqs=[LO,LO+12500,LO-12500,LO+17000]
        n=np.arange(20000)
        x=np.exp(2j*np.pi*17000*n/FS)
        a=HybridBank(freqs)
        t,y=a.push(x)
        b=HybridBank(freqs)
        chunks=[b.push(c) for c in np.array_split(x,37)]
        np.testing.assert_array_equal(t,np.concatenate([c[0] for c in chunks]))
        np.testing.assert_allclose(y,np.concatenate([c[1] for c in chunks]),atol=1e-12)
        np.testing.assert_allclose(y[:,3],1,atol=1e-10)

    def test_gap_epoch_and_dedup(self):
        p=HybridBank([LO,LO])
        self.assertEqual(p.frequencies,(LO,))
        p.push(np.zeros(300),0)
        with self.assertRaises(ValueError):
            p.push(np.zeros(1),301)
        self.assertEqual(p.received,300)
        origin=1234567
        f=LO+12500
        p=HybridBank([f],start_index=origin)
        n=origin+np.arange(TAPS+HOP)
        t,y=p.push(np.exp(2j*np.pi*(f-LO)*n/FS),origin)
        self.assertEqual(t[0],origin+(TAPS-1)/2)
        np.testing.assert_allclose(y[:,0],1,atol=1e-10)
        with self.assertRaises(ValueError):
            HybridBank([LO+FS//2])

    def test_dense_equivalence(self):
        freqs=list(range(156000000,162050001,12500))+[LO+17000]
        rng=np.random.default_rng(42)
        x=rng.standard_normal(20000)+1j*rng.standard_normal(20000)
        origin=1234567
        a=HybridBank(freqs,"dual",origin)
        b=HybridBank(freqs,"dense",origin)
        t,y=a.push(x,origin)
        chunks=[b.push(c) for c in np.array_split(x,29)]
        np.testing.assert_array_equal(t,np.concatenate([c[0] for c in chunks]))
        np.testing.assert_allclose(y,np.concatenate([c[1] for c in chunks]),atol=2e-12)
        self.assertEqual(b.routes.count("dense"),485)
        self.assertEqual(b.routes[-1],"ddc")
