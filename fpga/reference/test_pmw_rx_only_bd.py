"""Offline stock-overlay and linked-run hook checks without Vivado/network."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
FIRMWARE = ROOT / "firmware"
sys.path.insert(0, str(FIRMWARE))
from pmw_rx_only_bd import strip_stock_pluto_bd

# Unmodified ADI HDL (pinned build-script BSD license retained alongside fixture):
# https://github.com/analogdevicesinc/hdl/blob/1978df2985ce230f3a50b717accd7066609866ec/projects/pluto/system_bd.tcl
STOCK = (Path(__file__).parent / "fixtures/pluto_stock_system_bd_1978df2.tcl").read_text(encoding="utf-8")


@unittest.skipUnless(shutil.which("tclsh"), "requires Tcl (not Vivado)")
class RxOnlyBoard(unittest.TestCase):
    def tcl(self, script):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mock.tcl"
            path.write_text(script, encoding="utf-8")
            p = subprocess.run(["tclsh", str(path)], text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_exact_pinned_stock_overlay(self):
        with self.assertRaises(ValueError):
            strip_stock_pluto_bd(STOCK + "\n")
        result = strip_stock_pluto_bd(STOCK)
        calls = self.tcl("""
proc unknown {cmd args} { puts [list $cmd {*}$args] }
""" + result)
        for expected in (
            "ad_connect rx_clk_in axi_ad9361/rx_clk_in",
            "ad_connect axi_ad9361/l_clk axi_ad9361/clk",
            "ad_connect sys_200m_clk axi_ad9361/delay_clk",
            "ad_cpu_interconnect 0x79020000 axi_ad9361",
            "ad_connect gpio_o sys_ps7/GPIO_O",
            "ad_ip_parameter axi_ad9361 CONFIG.DAC_DATAPATH_DISABLE 1",
            "ad_connect txdata_o GND",
            "ad_connect tx_data_out GND",
            "ad_connect tx_clk_out axi_ad9361/tx_clk_out",
            "ad_connect tx_frame_out axi_ad9361/tx_frame_out",
            "ad_connect axi_ad9361/dac_data_i0 GND",
            "ad_connect axi_ad9361/adc_dovf GND",
        ):
            self.assertIn(expected, calls)
        for forbidden in ("axi_ad9361_adc_dma", "axi_ad9361_dac_dma", "fir_decimator",
                          "fir_interpolator", "axi_tdd", "axi_ad9361/tx_data_out", "cpack", "_HP1", "_HP2"):
            self.assertNotIn(forbidden, calls)

    def test_unmanaged_gray_hook_checks_and_hierarchy(self):
        script = (FIRMWARE / "build_pmw_pluto.tcl").read_text()
        hook = script.split("puts $ch {\n    # Bound")[1].split("\n  }\n  foreach helper")[0]
        self.assertIn("STEPS.OPT_DESIGN.TCL.PRE", script)
        self.assertIn("STEPS.OPT_DESIGN.TCL.POST", script)
        self.assertIn("-hierarchical_depth 12", script)
        self.tcl("""
set n 11
set nsrc 11
set calls 0
proc get_cells {args} {
  set result {}
  set prefix dst
  set count $::n
  if {[lindex $args 0] eq "-of_objects"} {set prefix src;set count $::nsrc}
  for {set i 0} {$i < $count} {incr i} {lappend result ${prefix}_$i}
  return $result
}
proc get_nets {args} { return [lindex $args end] }
proc get_pins {args} {
  if {[lindex $args 0] eq "-leaf"} {
    return i_system/pmw_rx/Q_[lindex $args 2]
  }
  set result {}
  for {set i 0} {$i < $::n} {incr i} { lappend result D_$i }
  return $result
}
proc validate_cells {args} {
  foreach {flag prefix} {-from src -to dst} {
    set ep [lindex $args [expr {[lsearch -exact $args $flag]+1}]]
    if {[llength $ep] != 11 || [llength [lsearch -all -glob $ep "${prefix}_*"]] != 11} {
      error "constraints require 11 FF cells at $flag"
    }
  }
  incr ::calls
}
proc set_max_delay {args} { validate_cells {*}$args }
proc set_bus_skew {args} { validate_cells {*}$args }
proc hook {} {
    # Bound""" + hook + """
}
hook
if {$calls != 4} {error "missing constraints"}
set n 10
if {![catch hook]} {error "missing destination flops accepted"}
set n 11
set nsrc 10
if {![catch hook]} {error "missing source flops accepted"}
""")


if __name__ == "__main__":
    unittest.main()
