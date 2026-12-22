"""Board launch guidance must use the exact deliverable's basename."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"firmware"))
from package_pluto_board import LAUNCHERS,readme_for_output
sys.path.pop(0)


class BoardLauncherReadmeTest(unittest.TestCase):
    def test_exact_filename_extraction_and_tcl(self):
        for name in ("pluto_area04_30.zip","board-A.01.ZIP","PMW_Pluto_Vivado_INPUT.zip"):
            archive=Path(name)
            with self.subTest(name=name):
                readme=readme_for_output(Path("other-builds")/archive)
                folder=f"C:/PMW/{archive.stem}"
                self.assertIn(f"Extract {name} to the fresh folder {folder}.",readme)
                self.assertIn(f"cd {folder}; exec cmd.exe /c start build_pmw_pluto.cmd",readme.splitlines()[5])
                self.assertIn("build_pmw_pluto.cmd",LAUNCHERS)
                self.assertNotIn("other-builds",readme)

    def test_unsafe_windows_and_tcl_names_fail_closed(self):
        for name in ("bad name.zip","bad;exec.zip","bad[exec].zip","bad$cmd.zip",
                     "dot..zip","CON.data.zip","lpt1.ZIP","plain.txt"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    readme_for_output(Path(name))

    @unittest.skipUnless(shutil.which("tclsh"),"tclsh unavailable")
    def test_guarded_ram_report_includes_lutram_and_logs_errors(self):
        command=r'''
set ::pmw_test_only 1
source firmware/build_pmw_pluto.tcl
set hook [open [file join [lindex $argv 0] hook.tcl] w]
set report [file join [lindex $argv 0] {with spaces.rpt}]
pmw_emit_ram_report $hook $report
close $hook
proc report_ram_utilization {args} {set ::got $args}
source [file join [lindex $argv 0] hook.tcl]
if {$::got ne [list -include_lutram -file $report]} {error "bad args: $::got"}
proc report_ram_utilization {args} {error "diagnostic failed"}
source [file join [lindex $argv 0] hook.tcl]
set note [open "$report.error.txt" r]
if {[string trim [read $note]] ne "diagnostic failed"} {error "missing failure note"}
close $note
'''
        with tempfile.TemporaryDirectory() as work:
            script=Path(work)/"test.tcl"
            script.write_text(command,encoding="ascii")
            subprocess.run(["tclsh",str(script),work],cwd=ROOT,check=True,capture_output=True)
