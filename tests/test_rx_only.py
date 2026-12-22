import tempfile
import unittest
from pathlib import Path

from pmw.rx_only import verify_rx_only


class RXOnlyTest(unittest.TestCase):
    def test_preflight_is_read_only(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            marker=root/"rx-only"
            cfg=dict(profile="standard",sample_rate_hz=12800000,lo_hz=162000000)
            def verify(required=False):
                return verify_rx_only(cfg,required=required,marker=marker,iio_root=root)
            verify()
            with self.assertRaisesRegex(ValueError,"device tree"):
                verify(True)
            marker.touch()
            with self.assertRaisesRegex(ValueError,"one AD9361"):
                verify()
            phy=root/"iio:device7"
            phy.mkdir()
            (phy/"name").write_text("ad9361-phy\n")
            sample=phy/"in_voltage_sampling_frequency"
            sample.write_text("30720000\n")
            lo=phy/"out_altvoltage0_RX_LO_frequency"
            lo.write_text("2400000000\n")
            with self.assertRaisesRegex(ValueError,"sampling_frequency"):
                verify(True)
            self.assertEqual(sample.read_text(),"30720000\n")
            sample.write_text("12800000\n")
            with self.assertRaisesRegex(ValueError,"RX_LO"):
                verify()
            self.assertEqual(lo.read_text(),"2400000000\n")
            lo.write_text("162000000\n")
            powerdown=phy/"out_altvoltage1_TX_LO_powerdown"
            powerdown.write_text("0\n")
            with self.assertRaisesRegex(ValueError,"TX_LO_powerdown"):
                verify(True)
            powerdown.write_text("1\n")
            verify(True)
            cfg["profile"]="compact"
            with self.assertRaisesRegex(ValueError,"Standard"):
                verify(True)
