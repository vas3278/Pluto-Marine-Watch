import unittest
import numpy as np
from streaming import PFB

class SelectedBinsTest(unittest.TestCase):
    def test_selected_stream_matches_full(self):
        rng = np.random.default_rng(42)
        x = rng.normal(size=20000) + 1j*rng.normal(size=20000)
        options = dict(taps_per_bin=16, cutoff=10500, window=("kaiser", 8))
        full = PFB(**options)
        selected = PFB(**options, selected_bins=[423, 412, 118, 120])
        for chunk in np.array_split(x, 7):
            t, y = full.push(chunk)
            ts, ys = selected.push(chunk)
            np.testing.assert_array_equal(t, ts)
            np.testing.assert_allclose(y[:, [423, 412, 118, 120]], ys)
    def test_invalid_bins(self):
        for bins in ([512], [-1], [1,1], [1.5]):
            with self.assertRaises(ValueError):
                PFB(selected_bins=bins)
