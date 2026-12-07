import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import sys
import zipfile
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"firmware"))
from package_vivado import package

class VivadoExchangeTests(unittest.TestCase):
    def test_input_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/"input.zip"
            package(output,"standard")
            with zipfile.ZipFile(output) as z:
                m=json.loads(z.read("INPUT_MANIFEST.json"))
                self.assertEqual(m["scope"],"standalone_receiver_not_board")
                self.assertEqual(m["vivado"],"2022.2")
                self.assertEqual(set(z.namelist()),set(m["files"])|{"INPUT_MANIFEST.json"})
                for name,digest in m["files"].items():
                    self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(),digest)
                for name in ("RUN_VIVADO.cmd","RUN_VIVADO.ps1","RUN_VIVADO.sh","generated/fir.mem","fpga/synthesis/synth_receiver.tcl"):
                    self.assertIn(name,m["files"])
                self.assertEqual(m["profile_id"],json.loads(z.read("generated/profile.json"))["profile_id"])
            with self.assertRaises(FileExistsError):package(output,"standard")
