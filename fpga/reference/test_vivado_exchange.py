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
    @unittest.skipUnless(shutil.which("tclsh"),"Tclsh required")
    def test_standalone_clock_and_strategy_probes(self):
        mock=r"""
set script [lindex $argv 0]
set argv [list [lindex $argv 1]]
foreach fn {read_verilog read_xdc auto_detect_xpm synth_design opt_design place_design route_design phys_opt_design report_utilization report_timing_summary report_timing report_drc write_checkpoint} {
 proc $fn {args} {puts [list [lindex [info level 0] 0] {*}$args]}
}
proc get_timing_paths {args} {
 if {[lsearch -exact $args -slack_lesser_than]>=0} {return {fm1 dma1 fm2}}
 return [list [lindex $args 1]]
}
proc get_property {prop path} {
 if {$path in {fm1 dma1 fm2}} {
  if {$prop eq "SLACK"} {return [dict get {fm1 -2.535 dma1 -1.909 fm2 -2.650} $path]}
  if {$path eq "dma1"} {return "dut/transport_inst/pcm_collect/reg/D"}
  if {$prop eq "STARTPOINT_PIN"} {return "dut/voice_inst/demod_inst/$path/C"}
  return "dut/voice_inst/pipelined_audio.audio_inst/$path/D"
 }
 if {$path eq "min" && $::env(PMW_TEST_HOLD_FAIL) eq "1"} {return -0.02}
 return 1.0
}
source $script
"""
        script=ROOT/"fpga/synthesis/synth_receiver.tcl"
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp)
            mock_path=tmp/"mock.tcl";mock_path.write_text(mock)
            for mhz,opt,hold_fail,expected in ((100,0,0,0),(95,1,0,0),(100,0,1,1),(90,0,0,1)):
                work=tmp/f"{mhz}-{opt}-{hold_fail}";work.mkdir()
                for name in ("profile.vh","fir.mem","fir_groups.mem","twiddle.mem","audio.mem","audio_groups.mem"):
                    (work/name).touch()
                (work/"receiver_profile.vh").write_text("localparam integer DYNAMIC_ROUTES=1;")
                env=dict(os.environ,PMW_PROBE_PHYS_OPT=str(opt),PMW_TEST_HOLD_FAIL=str(hold_fail))
                env.pop("PMW_PROBE_MHZ",None)
                if mhz!=100: env["PMW_PROBE_MHZ"]=str(mhz)
                run=subprocess.run(["tclsh",str(mock_path),str(script),str(work)],env=env,capture_output=True,text=True,timeout=15)
                self.assertEqual(run.returncode,expected,run.stdout+run.stderr)
                if mhz==90:
                    self.assertIn("must be 100 or 95",run.stderr)
                    self.assertNotIn("synth_design",run.stdout)
                    continue
                settings=dict(line.split("=") for line in (work/"probe_settings.rpt").read_text().splitlines())
                self.assertEqual(settings,dict(core_clock_mhz=str(mhz),clock_period_ns=f"{1000/mhz:.3f}",post_place_phys_opt_explore=str(opt)))
                self.assertIn("report_timing -delay_type max -max_paths 24 -nworst 1 -file critical_paths_routed.rpt",run.stdout)
                subsystem=(work/"timing_subsystems_routed.rpt").read_text().splitlines()
                self.assertIn("3 paths, limit 4000",subsystem[0])
                self.assertEqual(subsystem[2].split("\t")[:4],["fm","audio_fir","2","-2.650"])
                self.assertEqual(subsystem[3].split("\t")[:4],["dma","dma","1","-1.909"])
                if opt:
                    self.assertLess(run.stdout.index("phys_opt_design -directive Explore"),run.stdout.index("route_design"))
                    self.assertEqual((work/"probe_clock.xdc").read_text().strip(),"create_clock -name core_clk -period 10.526 [get_ports clk]")
                else:
                    self.assertIn("channelizer_clock.xdc",run.stdout)
                    self.assertNotIn("phys_opt_design",run.stdout)
                if hold_fail:
                    self.assertIn("100 MHz hold timing failed",run.stderr)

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
