"""Profile fingerprint regression, independent of Vivado."""
import json
from pathlib import Path
import tempfile
import unittest
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"fpga/synthesis"))
from prepare_channelizer import prepare,fingerprint

class ProfileFingerprintTests(unittest.TestCase):
    def test_reproducibility_and_sensitivity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a=prepare(root/"a","standard")
            b=prepare(root/"b","standard")
            c=prepare(root/"c","compact")
            ma,mb,mc=[json.loads((d/"profile.json").read_text()) for d in (a,b,c)]
            for directory in (a,b,c):
                for name in ("fir.mem","twiddle.mem","audio.mem"):
                    self.assertNotIn(b"\r",(directory/name).read_bytes())
            self.assertEqual(ma["profile_sha256"],mb["profile_sha256"])
            self.assertNotEqual(ma["profile_sha256"],mc["profile_sha256"])
            self.assertNotEqual(ma["profile_id"],mc["profile_id"])
            self.assertIn(f"32'h{ma['profile_id']:08x}",(a/"receiver_profile.vh").read_text())
            config={k:v for k,v in ma.items() if k not in ("profile_sha256","profile_id","profile_abi")}
            self.assertEqual(fingerprint(config,a),(ma["profile_sha256"],ma["profile_id"]))
            self.assertEqual(fingerprint(dict(reversed(list(config.items()))),a),fingerprint(config,a))
            changed=dict(config,lo_hz=config.get("lo_hz",0)+25000)
            self.assertEqual(fingerprint(changed,a),fingerprint(config,a))
            self.assertNotEqual(fingerprint(dict(config,hardware_channels=37),a),fingerprint(config,a))
            with (a/"audio.mem").open("ab") as stream:stream.write(b"0000\n")
            self.assertNotEqual(fingerprint(config,a),(ma["profile_sha256"],ma["profile_id"]))

    def test_standard_factory_and_custom_share_hardware_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            request=root/"single.json"
            request.write_text(json.dumps(dict(channels=[dict(frequency_hz=433000000,mode="IQ")])))
            dirs=[prepare(root/"a","standard"),prepare(root/"b","standard",request)]
            factory,custom=[json.loads((d/"profile.json").read_text()) for d in dirs]
            self.assertNotEqual(factory["plan_id"],custom["plan_id"])
            self.assertEqual(factory["profile_id"],custom["profile_id"])
            self.assertEqual(custom["profile_abi"],2)
            self.assertEqual((factory["channels"],custom["channels"]),(36,1))
            for d in dirs:
                self.assertIn("CHANNELS=36, IQ_CHANNELS=36, DYNAMIC_ROUTES=1",
                              (d/"receiver_profile.vh").read_text())

    def test_lean_standard_reduces_hardware_not_adc_or_digital_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            standard,lean=[prepare(root/str(n),"standard",standard_capacity=n) for n in (36,30)]
            a,b=[json.loads((d/"profile.json").read_text()) for d in (standard,lean)]
            for key in ("sample_rate_hz","fft_size","hop","lo_hz","route_control_abi","profile_abi"):
                self.assertEqual(a[key],b[key])
            for name in ("fir.mem","audio.mem","twiddle.mem"):
                self.assertEqual((standard/name).read_bytes(),(lean/name).read_bytes())
            self.assertNotEqual(a["profile_id"],b["profile_id"])
            self.assertEqual((b["channels"],b["voice_channels"],b["digital_channels"]),(30,24,6))
            self.assertEqual({r["frequency_hz"] for r in a["routes"] if r["kind"]=="digital"},
                             {r["frequency_hz"] for r in b["routes"] if r["kind"]=="digital"})
            self.assertIn("CHANNELS=30, IQ_CHANNELS=30, DYNAMIC_ROUTES=1",
                          (lean/"receiver_profile.vh").read_text())
            with self.assertRaisesRegex(ValueError,"only by Standard"):
                prepare(root/"invalid","compact",standard_capacity=30)

if __name__=="__main__":unittest.main()
