import hashlib
import os
import shutil
import subprocess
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
                self.assertEqual(set(z.namelist()),set(m["files"])|{"INPUT_MANIFEST.json","INPUT_SHA256SUMS"})
                sums=z.read("INPUT_SHA256SUMS").decode("ascii")
                self.assertEqual(sums,"".join(f"{digest}  {name}\n" for name,digest in sorted(m["files"].items())))
                for name,digest in m["files"].items():
                    self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(),digest)
                for name in ("RUN_VIVADO.cmd","RUN_VIVADO.ps1","RUN_VIVADO.sh","generated/fir.mem","fpga/synthesis/synth_receiver.tcl"):
                    self.assertIn(name,m["files"])
                self.assertEqual(m["profile_id"],json.loads(z.read("generated/profile.json"))["profile_id"])
            with self.assertRaises(FileExistsError):package(output,"standard")

    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("zip"),"Linux zip required")
    def test_linux_launcher_failure_and_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);archive=root/"input.zip";package(archive,"standard")
            for code in (0,7):
                work=root/str(code);work.mkdir()
                with zipfile.ZipFile(archive) as z:z.extractall(work)
                fake=work/"fake_vivado"
                fake.write_text('#!/bin/sh\nif [ "$1" = "-version" ]; then echo "Vivado v2022.2"; exit 0; fi\necho mock > generated/utilization_synth.rpt\necho checkpoint > generated/synthesized.dcp\nexit '+str(code)+'\n')
                fake.chmod(0o755)
                env=dict(os.environ,PMW_VIVADO=str(fake))
                run=subprocess.run(["bash","RUN_VIVADO.sh"],cwd=work,env=env,timeout=30)
                self.assertEqual(run.returncode,code)
                with zipfile.ZipFile(work/"PMW_Vivado_RESULT.zip") as z:
                    self.assertEqual(json.loads(z.read("status.json"))["exit_code"],code)
                    self.assertIn("utilization_synth.rpt",z.namelist())
                    self.assertIn("INPUT_MANIFEST.json",z.namelist())
                    self.assertIn("synthesized.dcp",z.namelist())
                    with zipfile.ZipFile(work/"PMW_Vivado_REPORTS.zip") as reports:
                        self.assertEqual(set(reports.namelist()),set(z.namelist())-{"synthesized.dcp"})
                        for name in reports.namelist():
                            self.assertEqual(reports.read(name),z.read(name))

    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("zip"),"Linux zip required")
    def test_linux_rejects_modified_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);archive=root/"input.zip";package(archive,"standard")
            with zipfile.ZipFile(archive) as z:z.extractall(root)
            (root/"generated/fir.mem").write_bytes(b"modified")
            fake=root/"fake_vivado"
            fake.write_text("#!/bin/sh\ntouch invoked\nexit 0\n")
            fake.chmod(0o755)
            run=subprocess.run(["bash","RUN_VIVADO.sh"],cwd=root,env=dict(os.environ,PMW_VIVADO=str(fake)),timeout=30)
            self.assertNotEqual(run.returncode,0)
            self.assertFalse((root/"invoked").exists())
            with zipfile.ZipFile(root/"PMW_Vivado_REPORTS.zip") as z:
                self.assertIn("input_check.txt",z.namelist())
                self.assertIn("launcher_error.txt",z.namelist())

    @unittest.skipUnless(sys.platform=="win32","Windows PowerShell required")
    def test_windows_launcher_success_failure_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);archive=root/"input.zip";package(archive,"standard")
            for mode in ("success","failure","tamper"):
                work=root/mode;work.mkdir()
                with zipfile.ZipFile(archive) as z:z.extractall(work)
                code=7 if mode=="failure" else 0
                fake=work/"fake_vivado.cmd"
                fake.write_text('@echo off\nif "%1"=="-version" (\n echo Vivado v2022.2\n exit /b 0\n)\necho mock > generated\\utilization_synth.rpt\necho checkpoint > generated\\synthesized.dcp\necho invoked > invoked.txt\nexit /b '+str(code)+'\n')
                if mode=="tamper":(work/"generated/fir.mem").write_bytes(b"modified")
                env=dict(os.environ,PMW_VIVADO=str(fake))
                run=subprocess.run(["powershell.exe","-NoProfile","-ExecutionPolicy","Bypass","-File","RUN_VIVADO.ps1"],cwd=work,env=env,timeout=60)
                with zipfile.ZipFile(work/"PMW_Vivado_RESULT.zip") as z:
                    diagnostics="\n".join(z.read(name).decode("utf-8-sig",errors="replace") for name in ("launcher_error.txt","version.txt","console.txt") if name in z.namelist())
                    self.assertEqual(run.returncode,1 if mode=="tamper" else code,diagnostics)
                    self.assertEqual(json.loads(z.read("status.json").decode("utf-8-sig"))["exit_code"],run.returncode)
                    self.assertIn("INPUT_MANIFEST.json",z.namelist())
                    with zipfile.ZipFile(work/"PMW_Vivado_REPORTS.zip") as reports:
                        self.assertEqual(set(reports.namelist()),set(z.namelist())-{"synthesized.dcp"})
                    if mode=="tamper":
                        self.assertIn("launcher_error.txt",z.namelist())
                        self.assertFalse((work/"invoked.txt").exists())
                    else:
                        self.assertIn("utilization_synth.rpt",z.namelist())
                        self.assertIn("synthesized.dcp",z.namelist())
