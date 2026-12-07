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
            self.assertNotEqual(fingerprint(changed,a),fingerprint(config,a))
            with (a/"audio.mem").open("ab") as stream:stream.write(b"0000\n")
            self.assertNotEqual(fingerprint(config,a),(ma["profile_sha256"],ma["profile_id"]))

if __name__=="__main__":unittest.main()
