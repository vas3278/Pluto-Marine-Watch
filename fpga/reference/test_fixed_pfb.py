import unittest
import numpy as np
from fixed_pfb import FixedPFB,adc_quantize,round_shift,TAPS,HOP
from fixed_benchmark import floating,test_signal,db

class FixedTests(unittest.TestCase):
    def test_rounding(self):
        np.testing.assert_array_equal(round_shift(np.array([-5,-3,-1,1,3,5]),1),[-3,-2,-1,1,2,3])

    def test_reference(self):
        x=test_signal(16)
        i,q,_=adc_quantize(x,12)
        xq=(i+1j*q)/2047
        for bins in (512,1024):
            p=FixedPFB(bins)
            t,y=p.push(x)
            ref=floating(xq,bins,p.h/p.gain)
            self.assertLess(db(np.sqrt(np.mean(abs(y-ref)**2))),-115)
            self.assertLess(db(np.max(abs(y-ref))),-100)
            self.assertEqual(p.fft.saturations,0)
            self.assertEqual(p.adc_clipped_components,0)

    def test_exact_chunk_and_epoch(self):
        origin=1234567
        x=test_signal(12,origin)
        a=FixedPFB(1024,start_index=origin)
        t,i,q=a.push_integer(x,origin)
        b=FixedPFB(1024,start_index=origin)
        chunks=[b.push_integer(c) for c in np.array_split(x,37)]
        for expected,j in ((t,0),(i,1),(q,2)):
            np.testing.assert_array_equal(expected,np.concatenate([c[j] for c in chunks]))
        self.assertEqual(t[0],origin+(TAPS-1)/2)
        with self.assertRaises(ValueError):
            b.push([0],origin+len(x)+1)

    def test_headroom_and_adc_clip(self):
        p=FixedPFB(1024,adc_bits=16)
        x=np.full(TAPS+HOP,1+1j)
        t,y=p.push(x)
        self.assertEqual(p.fft.saturations,0)
        self.assertEqual(p.adc_clipped_components,0)
        np.testing.assert_allclose(y[:,0],1+1j,atol=2e-6)
        p.push([2-2j])
        self.assertEqual(p.adc_clipped_components,2)
