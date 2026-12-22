"""Exercise the actual board Tcl constraints against narrowly typed fake netlists."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
MOCK=r'''
set ::pmw_test_only 1
source [lindex $argv 0]
set prefix /system/pmw_rx/inst/receiver_inst/
set clocks {}
set fanin {}
set cells {}
foreach {from to clock_src clock_dst pin} {
 reset_inst/request_token_reg {reset_inst/request_token_sync_reg[0]} clk_fpga_0 rx_clk D
 reset_inst/adc_reset_ack_reg {reset_inst/ack_sync_reg[0]} rx_clk clk_fpga_0 D
 receiver_inst/epoch_failed_reg {receiver_inst/fault_sync_reg[0]} clk_fpga_0 rx_clk D
 {fifo_inst/core_reset_pipe_reg[1]} {fifo_inst/core_up_sync_reg[0]} clk_fpga_0 rx_clk D
 {reset_inst/hold_sync_reg[1]} {fifo_inst/adc_up_sync_reg[0]} rx_clk clk_fpga_0 D
 fifo_inst/adc_overflow_reg {fifo_inst/overflow_sync_reg[0]} rx_clk clk_fpga_0 D
 control_inst/core_inst/run_enable_reg {reset_inst/hold_sync_reg[0]} clk_fpga_0 rx_clk PRE
 control_inst/core_inst/run_enable_reg {reset_inst/hold_sync_reg[1]} clk_fpga_0 rx_clk PRE
} {
 dict set clocks $prefix$from/C $clock_src
 dict set clocks $prefix$to/C $clock_dst
 dict set fanin $prefix$to/$pin $prefix$from
 lappend cells $prefix$from $prefix$to
}
set cells [lsort -unique $cells]
proc get_property {name obj} {if {$name eq "ASYNC_REG"} {return TRUE};return $obj}
proc get_cells {args} {return $::cells}
proc get_pins {args} {return "[lindex $args 2]/[lindex [lindex $args end] end]"}
proc get_clocks {args} {return [dict get $::clocks [lindex $args end]]}
proc all_fanin {args} {return [dict get $::fanin [lindex $args end]]}
set max {}
set false {}
proc set_max_delay {args} {lappend ::max $args}
proc set_false_path {args} {lappend ::false $args}
set audit [lindex $argv 1]
pmw_exact_cdc $audit
if {[llength $max]!=6 || [llength $false]!=2} {error "wrong scoped path count"}
foreach ex $max {
 if {[lindex $ex 0] ne "-datapath_only" || [lindex $ex 5]!=10.0 || ![string match */D [lindex $ex 4]]} {error "bad D endpoint $ex"}
}
foreach ex $false {
 if {![string match */PRE [lindex $ex 3]]} {error "bad reset endpoint $ex"}
}
lappend cells /alternate/pmw_rx/inst/reset_inst/request_token_reg
if {![catch {pmw_exact_cdc $audit} why] || ![string match {*exactly one cell*} $why]} {error "duplicate not rejected"}
set cells [lrange $cells 0 end-1]
dict set clocks "${prefix}reset_inst/request_token_reg/C" other_clk
if {![catch {pmw_exact_cdc $audit} why] || ![string match {*exactly the clock*} $why]} {error "wrong clock not rejected"}
dict set clocks "${prefix}reset_inst/request_token_reg/C" clk_fpga_0
dict set fanin "${prefix}reset_inst/request_token_sync_reg\[0\]/D" /unknown
if {![catch {pmw_exact_cdc $audit} why] || ![string match {*unexpected startpoints*} $why]} {error "alien source not rejected"}
dict set fanin "${prefix}reset_inst/request_token_sync_reg\[0\]/D" "${prefix}reset_inst/request_token_reg"
rename get_property property_original
proc get_property {name obj} {if {$name eq "ASYNC_REG"} {return FALSE}; return [property_original $name $obj]}
if {![catch {pmw_exact_cdc $audit} why] || ![string match {*lacks ASYNC_REG*} $why]} {error "missing ASYNC_REG not rejected"}
rename get_property {}
rename property_original get_property
dict set fanin "${prefix}reset_inst/request_token_sync_reg\[0\]/D" {first second}
if {![catch {pmw_exact_cdc $audit} why] || ![string match {*expected one*} $why]} {error "multiple sources not rejected"}
dict set fanin "${prefix}reset_inst/request_token_sync_reg\[0\]/D" "${prefix}reset_inst/request_token_reg"
set clone "${prefix}control_inst/core_inst/run_enable_reg_replica_1"
dict set fanin "${prefix}reset_inst/hold_sync_reg\[0\]/PRE" $clone
dict set clocks $clone/C clk_fpga_0
pmw_exact_cdc $audit
if {![string match *replica* [lindex $false end-1]]} {error "replica not included"}
puts PASS
'''


class BoardCdcConstraintTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("tclsh"),"tclsh unavailable")
    def test_exact_pins_unique_clock_and_sources(self):
        with tempfile.TemporaryDirectory() as work:
            scratch=Path(work)
            script=scratch/"mock.tcl"
            script.write_text(MOCK,encoding="ascii")
            result=subprocess.run(["tclsh",str(script),str(ROOT/"firmware/build_pmw_pluto.tcl"),
                                   str(scratch/"audit.rpt")],check=True,capture_output=True,text=True)
            self.assertEqual(result.stdout.strip(),"PASS")
