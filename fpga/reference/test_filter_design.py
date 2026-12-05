import unittest
import numpy as np
from filter_design import primary_coefficients, quantize, metrics

class FilterDesignTests(unittest.TestCase):
    def test_float(self):
        h=primary_coefficients()
        self.assertEqual(len(h),8192)
        np.testing.assert_allclose(h,h[::-1],atol=1e-15)
        self.assertAlmostEqual(h.sum(),1)
        m=metrics(h)
        self.assertLess(m["passband_loss_db"],.35)
        self.assertGreater(m["stopband_rejection_db"],80)
    def test_quantized(self):
        h=primary_coefficients()
        for bits in (12,14,16,18):
            q,g=quantize(h,bits)
            self.assertLessEqual(abs(q).max(),(1<<(bits-1))-1)
            np.testing.assert_array_equal(q,q[::-1])
            m=metrics(q/g)
            self.assertLess(m["passband_loss_db"],.35)
            self.assertGreater(m["stopband_rejection_db"],74 if bits==12 else 80)
