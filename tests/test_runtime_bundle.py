import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from tools.package_pluto_runtime import build
from unittest.mock import patch
from tools.pluto_runtime import preflight,main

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
                for name in ("pmw/index.html","pmw/channel_history.js","pmw/receiver_service.py","protocol/framing.py","config/marine_default.json","config/marine_standard_priorities.json","pmw/route_control.py"):
                    self.assertIn(name,m["sha256"])
                z.extractall(root/"runtime")
            for module in ("pmw.receiver_http","pmw.receiver_service"):
                subprocess.run([sys.executable,"-m",module,"--help"],cwd=root/"runtime",check=True,capture_output=True,timeout=20)
            with self.assertRaises(FileExistsError):build(a)

    def test_preflight_invalid_budgets(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):preflight(d,2000000,1000000,0)

    def test_launcher_forwards_explicit_runtime_plan_and_bench_opts(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            capture=root/"input"
            plan=root/"plan"
            route=root/"routes"
            for path in (capture,plan,route):
                path.touch()
            argv=["pmw-runtime","start","--storage",str(root),"--quota-bytes","1",
                  "--physical-limit","1048576","--reserve-bytes","0","--input",str(capture),
                  "--input-format","dma_pages","--plan",str(plan),"--allow-extended-tuning",
                  "--bench-route-control",str(route),"--confirm-bench-rf-configured"]
            with (patch.object(sys,"argv",argv), patch("tools.pluto_runtime.preflight",return_value={"storage":str(root)}),
                  patch("tools.pluto_runtime.os.chdir"),patch("tools.pluto_runtime.os.execv") as launch):
                main()
            args=launch.call_args.args[1]
            self.assertIn("pmw.receiver_service",args)
            self.assertEqual(args[args.index("--plan")+1],str(plan))
            self.assertEqual(args[args.index("--bench-route-control")+1],str(route))
            self.assertIn("--allow-extended-tuning",args)
            self.assertIn("--confirm-bench-rf-configured",args)
