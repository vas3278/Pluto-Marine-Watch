import json
from pathlib import Path
import tempfile
import unittest
import sys
import zipfile
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"firmware"))
from inspect_vivado_result import inspect

class VivadoResultTests(unittest.TestCase):
    def test_result_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"input.zip";dst=Path(tmp)/"result.zip"
            m=dict(scope="standalone_receiver_not_board",revision="abc",profile="standard",profile_id=123)
            raw=json.dumps(m)
            with zipfile.ZipFile(src,"w") as z:z.writestr("INPUT_MANIFEST.json",raw)
            def result(exit_code=0,manifest=raw,complete=True,unsafe=False):
                with zipfile.ZipFile(dst,"w") as z:
                    z.writestr("INPUT_MANIFEST.json",manifest)
                    z.writestr("status.json",json.dumps(dict(scope=m["scope"],exit_code=exit_code)))
                    z.writestr("version.txt","Vivado v2022.2")
                    if complete:
                        for name in ("utilization_synth.rpt","timing_synth.rpt","drc_routed.rpt"):z.writestr(name,"fixture")
                        z.writestr("utilization_routed.rpt","| Slice LUTs | 1200 | 0 | 17600 |\n| DSPs | 20 | 0 | 80 |")
                        z.writestr("timing_routed.rpt","WNS(ns) TNS(ns) Failing Total WHS(ns) THS(ns) Failing Total\n-----\n0.500 0.000 0 100 0.100 0.000 0 100\n")
                    if unsafe:z.writestr("../outside","bad")
            result();r=inspect(src,dst)
            self.assertTrue(r["reports_complete"]);self.assertFalse(r["hardware_signoff"])
            self.assertEqual(r["resources"]["DSPs"],20);self.assertEqual(r["timing"]["wns_ns"],0.5)
            result(exit_code=1,complete=False)
            self.assertFalse(inspect(src,dst)["reports_complete"])
            result(manifest="{}")
            with self.assertRaisesRegex(ValueError,"manifest"):inspect(src,dst)
            result(unsafe=True)
            with self.assertRaisesRegex(ValueError,"unsafe"):inspect(src,dst)

if __name__=="__main__":unittest.main()
