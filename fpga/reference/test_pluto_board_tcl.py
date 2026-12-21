"""Offline regression for the board module-reference setup and failure marker."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]

@unittest.skipUnless(shutil.which("tclsh"),"requires Tcl (not Vivado)")
class PlutoBoardTclTests(unittest.TestCase):
    def test_module_reference_has_project_headers_before_creation(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            shutil.copyfile(ROOT/"fpga/synthesis/pmw_pluto_rx.sv",folder/"pmw_pluto_rx.sv")
            shutil.copyfile(ROOT/"firmware/pmw_pluto_bd.tcl",folder/"hook.tcl")
            for name in ("profile.vh","receiver_profile.vh","fir.mem","audio.mem","twiddle.mem"):
                (folder/name).write_text("// fixture\n")
            mock=folder/"test.tcl"
            mock.write_text("""
set ::headers [dict create]
proc add_files {args} {
  foreach file [lindex $args end] {
    if {[string match *.vh $file]} {dict set ::headers [file tail $file] added}
  }
}
proc get_bd_cells {args} {
  set name [lindex $args end]
  if {$name eq "pmw_rx"} {return {}}
  return $name
}
proc get_files {args} {return [lindex $args end]}
proc get_property {args} {return {}}
proc current_fileset {} {return sources_1}
proc current_project {} {return pluto}
proc set_property {key value object} {
  if {$key eq "FILE_TYPE" && $value eq "Verilog Header"} {
    set h [file tail $object]
    if {![dict exists $::headers $h]} {error "type assigned before add_files: $h"}
    dict set ::headers $h typed
  }
}
proc create_bd_cell {args} {
  foreach h {profile.vh receiver_profile.vh} {
    if {![dict exists $::headers $h] || [dict get $::headers $h] ne "typed"} {
      error "header not registered before create_bd_cell: $h"
    }
  }
}
foreach cmd {update_compile_order ad_connect ad_ip_instance ad_ip_parameter ad_cpu_interconnect
             ad_mem_hp0_interconnect ad_cpu_interrupt validate_bd_design save_bd_design} {
  proc $cmd {args} {}
}
source hook.tcl
if {![info exists ::pmw_bd_hook_complete]} {error "hook did not complete"}
""")
            subprocess.run(["tclsh",str(mock)],cwd=folder,check=True,capture_output=True)

    def test_tcl_failure_writes_status_even_without_board_output(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            shutil.copyfile(ROOT/"firmware/build_pmw_pluto.tcl",folder/"build_pmw_pluto.tcl")
            mock=folder/"test.tcl"
            mock.write_text("proc version {args} {return unsupported}\nsource build_pmw_pluto.tcl\n")
            result=subprocess.run(["tclsh",str(mock)],cwd=folder,text=True,capture_output=True)
            self.assertEqual(result.returncode,1)
            self.assertIn("Use Vivado 2022.2",result.stderr)
            self.assertEqual((folder/"pmw_board_tcl_status.txt").read_text().strip(),"1")
            self.assertFalse((folder/"board_output").exists())

if __name__=="__main__":
    unittest.main()
