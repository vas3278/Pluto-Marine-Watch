"""Regression for the provisional architecture parameters and grid mapping."""
import unittest
import numpy as np
from streaming import PFB

class BaselineTests(unittest.TestCase):
    def test_primary_bank(self):
        p = PFB(taps_per_bin=16)
        self.assertEqual(p.length,8192)
        self.assertEqual(p.fs/p.hop,50000)
        self.assertEqual(p.fs/p.bins,25000)
        n=np.arange(16384)
        t,y=p.push(np.exp(2j*np.pi*250000*n/p.fs))
        np.testing.assert_allclose(y[:,10],1,atol=1e-10)
    def test_grid_partition(self):
        offsets=np.arange(-3025000,3025001,12500)
        primary=offsets[offsets%25000==0]
        extra=offsets[offsets%25000!=0]
        self.assertEqual(len(primary),243)
        self.assertEqual(len(extra),242)
        self.assertEqual(len(offsets),485)
