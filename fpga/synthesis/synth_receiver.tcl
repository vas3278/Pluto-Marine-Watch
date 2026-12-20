# Run from repository root after prepare_channelizer.py.
# vivado -mode batch -source fpga/synthesis/synth_receiver.tcl -tclargs build/standard
if {[llength $argv] != 1} {error "Specify generated profile directory"}
set root [file normalize [file join [file dirname [info script]] ..]]
set out [file normalize [lindex $argv 0]]
foreach f {profile.vh receiver_profile.vh fir.mem twiddle.mem audio.mem} {
 if {![file exists [file join $out $f]]} {error "Missing generated file $f"}
}
cd $out
read_verilog -sv [glob [file join $root rtl *.sv]]
read_verilog -sv [file join $root synthesis pmw_receiver_synth.sv]
read_xdc [file join $root synthesis channelizer_clock.xdc]
# Dynamic Standard models an internal block: the AXI configuration signals
# must not consume package I/O pins in this standalone resource run.
set profile_header [open receiver_profile.vh r]
set dynamic_routes [regexp {DYNAMIC_ROUTES[[:space:]]*=[[:space:]]*1} [read $profile_header]]
close $profile_header
set synth_mode [list]
if {$dynamic_routes} {set synth_mode [list -mode out_of_context]}
auto_detect_xpm
synth_design -top pmw_receiver_synth -part xc7z010clg225-1 -include_dirs [list $out] {*}$synth_mode
report_utilization -file utilization_synth.rpt
report_utilization -hierarchical -file utilization_hierarchical_synth.rpt
report_timing_summary -file timing_synth.rpt
report_timing -delay_type max -max_paths 12 -nworst 2 -file critical_paths_synth.rpt
write_checkpoint -force synthesized.dcp
opt_design
report_utilization -file utilization_opt.rpt
report_utilization -hierarchical -file utilization_hierarchical_opt.rpt
place_design
report_utilization -file utilization_placed.rpt
report_timing_summary -file timing_placed.rpt
route_design
report_utilization -file utilization_routed.rpt
report_timing_summary -file timing_routed.rpt
report_drc -file drc_routed.rpt
write_checkpoint -force routed.dcp
set paths [get_timing_paths -delay_type max -max_paths 1]
if {[llength $paths]==0} {error "No constrained timing paths"}
if {[get_property SLACK [lindex $paths 0]]<0} {error "100 MHz timing failed"}
