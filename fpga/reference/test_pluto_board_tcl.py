"""Offline regression for Pluto module registration, DMA attachment and failure marker."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]

@unittest.skipUnless(shutil.which("tclsh"),"requires Tcl (not Vivado)")
class PlutoBoardTclTests(unittest.TestCase):
    def run_bd_hook(self, break_connection=False):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            shutil.copyfile(ROOT/"fpga/synthesis/pmw_pluto_rx.sv",folder/"pmw_pluto_rx.sv")
            shutil.copyfile(ROOT/"firmware/pmw_pluto_bd.tcl",folder/"hook.tcl")
            for name in ("profile.vh","receiver_profile.vh","fir.mem","fir_groups.mem","audio.mem","audio_groups.mem","twiddle.mem"):
                (folder/name).write_text("// fixture\n")
            mock=folder/"test.tcl"
            mock.write_text("""
set ::headers [dict create]
set ::edges {}
set ::hp0_enabled 0
set ::mapped 0
proc ad_ip_parameter {cell key value} {
  if {$cell eq "sys_ps7" && $key eq "CONFIG.PCW_USE_S_AXI_HP0" && $value eq "1"} {
    set ::hp0_enabled 1
  }
}
proc ad_connect {a b} {
  if {$b eq "sys_ps7/S_AXI_HP0" && !$::hp0_enabled} {error "HP0 must be enabled first"}
  lappend ::edges [list $a $b]
}
proc get_bd_intf_pins {args} {return [lindex $args end]}
proc get_bd_intf_nets {args} {
  set pin [lindex $args end]
  if {$pin eq "sys_ps7/S_AXI_HP0" && [lindex $::argv 0] eq "broken"} {return {}}
  foreach link $::edges {
    if {$pin in $link} {return [join $link +]}
  }
  return {}
}
proc get_bd_addr_spaces {pin} {
  if {$pin eq "pmw_rx_dma/m_dest_axi"} {return dma_address_space}
  error "unexpected master address space: $pin"
}
proc get_bd_addr_segs {pin} {
  if {$pin eq "sys_ps7/S_AXI_HP0/HP0_DDR_LOWOCM"} {return hp0_ddr_seg}
  error "unexpected slave address segment: $pin"
}
proc create_bd_addr_seg {args} {
  if {$args ne {-range 0x20000000 -offset 0x00000000 dma_address_space hp0_ddr_seg SEG_sys_ps7_HP0_DDR_LOWOCM}} {
    error "unexpected DMA address mapping: $args"
  }
  if {{pmw_rx_dma/m_dest_axi sys_ps7/S_AXI_HP0} ni $::edges ||
      {sys_cpu_clk sys_ps7/S_AXI_HP0_ACLK} ni $::edges} {
    error "DMA or HP0 clock missing"
  }
  set ::mapped 1
}
proc validate_bd_design {} {
  if {!$::mapped} {error "DDR mapping missing before BD validation"}
}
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
foreach cmd {update_compile_order ad_ip_instance ad_cpu_interconnect ad_cpu_interrupt save_bd_design} {
  proc $cmd {args} {}
}
source hook.tcl
if {![info exists ::pmw_bd_hook_complete]} {error "hook did not complete"}
""")
            mode="broken" if break_connection else "connected"
            return subprocess.run(["tclsh",str(mock),mode],cwd=folder,text=True,capture_output=True)

    def test_module_headers_and_direct_hp0_connected_before_validation(self):
        result=self.run_bd_hook()
        self.assertEqual(result.returncode,0,result.stderr)

    def test_disconnected_hp0_aborts_before_validation(self):
        result=self.run_bd_hook(break_connection=True)
        self.assertEqual(result.returncode,1)
        self.assertIn("PMW DMA destination is not connected directly to PS HP0",result.stderr)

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
