"""Test staging without Vivado using a minimal local git fixture."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"firmware"))
import prepare_pmw_hdl as staging

class HdlStagingTests(unittest.TestCase):
    def test_pinned_export_and_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);hdl=root/"upstream";hdl.mkdir()
            def git(*args):
                return subprocess.check_output(["git","-C",str(hdl),*args],text=True).strip()
            git("init");git("config","user.email","fixture@example.invalid");git("config","user.name","Fixture")
            project=hdl/"projects/pluto";project.mkdir(parents=True)
            stock=project/"system_bd.tcl";stock.write_text("# stock\n")
            git("add",".");git("commit","-m","fixture")
            revision=git("rev-parse","HEAD")
            output=root/"out"
            with self.assertRaisesRegex(ValueError,"revision"):
                staging.prepare_tree(hdl,output,"compact")
            with patch.dict(staging.LOCK,submodules={"hdl":revision}):
                with self.assertRaises(ValueError):
                    staging.prepare_tree(hdl,hdl/"bad","compact")
                stock.write_text("# dirty\n")
                with self.assertRaisesRegex(ValueError,"dirty"):
                    staging.prepare_tree(hdl,output,"compact")
                git("checkout","--","projects/pluto/system_bd.tcl")
                staging.prepare_tree(hdl,output,"compact")
                self.assertEqual(git("status","--porcelain"),"")
                self.assertEqual((output/"projects/pluto/system_bd.tcl").read_text(),"# stock\n")
                pmw=output/"projects/pluto/pmw"
                manifest=json.loads((pmw/"integration-manifest.json").read_text())
                self.assertFalse(manifest["vivado_validated"])
                self.assertFalse(manifest["bd_hook_applied"])
                self.assertEqual(manifest["upstream_hdl"],revision)
                self.assertEqual(manifest["profile_id"],json.loads((pmw/"profile.json").read_text())["profile_id"])
                for name,digest in manifest["files"].items():
                    self.assertEqual(hashlib.sha256((pmw/name).read_bytes()).hexdigest(),digest)
                with self.assertRaises(ValueError):
                    staging.prepare_tree(hdl,output,"compact")
                from fpga.synthesis.prepare_channelizer import prepare
                standalone=prepare(root/"standalone","standard",standard_capacity=30)
                for requested in (30,36):
                    out=root/f"standard-{requested}"
                    staging.prepare_tree(hdl,out,"standard",standard_capacity=requested)
                    board=out/"projects/pluto/pmw"
                    manifest=json.loads((board/"integration-manifest.json").read_text())
                    self.assertEqual(manifest["hardware_channels"],requested)
                    self.assertEqual(manifest["hardware_iq_channels"],requested)
                    self.assertIn(f"#define PMW_DT_ROUTE_CAPACITY {requested}",
                                  (board/"pmw_profile_dt.h").read_text())
                    fir=[int(x,16) for x in (board/"fir.mem").read_text().split()]
                    fir_rows=[int(x,16) for x in (board/"fir_groups.mem").read_text().split()]
                    self.assertEqual(len(fir_rows),1024)
                    self.assertEqual(fir,[(row>>(16*lane))&0xffff for row in fir_rows for lane in range(8)])
                    coeffs=[int(x,16) for x in (board/"audio.mem").read_text().split()]
                    groups=[int(x,16) for x in (board/"audio_groups.mem").read_text().split()]
                    self.assertEqual(len(groups),256)
                    for phase in range(8):
                        unpacked=[(groups[32*phase+i//4]>>(16*(i%4)))&0xffff for i in range(128)]
                        self.assertEqual(unpacked[:65],coeffs[65*phase:65*(phase+1)])
                        self.assertEqual(unpacked[65:],[0]*63)
                    if requested==30:
                        for name in ("profile.json","receiver_profile.vh","fir.mem","fir_groups.mem","audio.mem","audio_groups.mem","twiddle.mem"):
                            self.assertEqual((board/name).read_bytes(),(standalone/name).read_bytes())
                with self.assertRaisesRegex(ValueError,"capacity"):
                    staging.prepare_tree(hdl,root/"bad-compact","compact",standard_capacity=30)

if __name__=="__main__":unittest.main()
