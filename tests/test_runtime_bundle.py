import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from tools.package_pluto_runtime import build
from tools.pluto_runtime import preflight

class RuntimeBundleTest(unittest.TestCase):
    def test_bundle_reproducible_and_importable(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            a=build(root/"a.zip");b=build(root/"b.zip")
            self.assertEqual(a.read_bytes(),b.read_bytes())
            with zipfile.ZipFile(a) as z:
                m=json.loads(z.read("MANIFEST.json"))
                self.assertEqual(set(z.namelist()),set(m["sha256"])|{"MANIFEST.json"})
                for name,digest in m["sha256"].items():
                    self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(),digest)
                for name in ("pmw/index.html","pmw/channel_history.js","pmw/receiver_service.py","protocol/framing.py","config/marine_default.json"):
                    self.assertIn(name,m["sha256"])
                z.extractall(root/"runtime")
            for module in ("pmw.receiver_http","pmw.receiver_service"):
                subprocess.run([sys.executable,"-m",module,"--help"],cwd=root/"runtime",check=True,capture_output=True,timeout=20)
            with self.assertRaises(FileExistsError):build(a)

    def test_preflight_invalid_budgets(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):preflight(d,2000000,1000000,0)
