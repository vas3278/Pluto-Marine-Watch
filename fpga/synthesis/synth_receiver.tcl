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
# Dynamic Standard models an internal block: the AXI configuration signals
# must not consume package I/O pins in this standalone resource run.
set profile_header [open receiver_profile.vh r]
set dynamic_routes [regexp {DYNAMIC_ROUTES[[:space:]]*=[[:space:]]*1} [read $profile_header]]
close $profile_header
set synth_mode [list]
if {$dynamic_routes} {set synth_mode [list -mode out_of_context]}
# Reproducible default: 100 MHz, same implementation baseline as Standard 07.
# Opt-in alternatives are standalone diagnostics, not board profiles.
set core_mhz 100
if {[info exists env(PMW_PROBE_MHZ)]} {set core_mhz $env(PMW_PROBE_MHZ)}
set explore 0
if {[info exists env(PMW_PROBE_PHYS_OPT)]} {set explore $env(PMW_PROBE_PHYS_OPT)}
if {$core_mhz ni {100 95}} {error "PMW_PROBE_MHZ must be 100 or 95"}
if {$explore ni {0 1}} {error "PMW_PROBE_PHYS_OPT must be 0 or 1"}
if {!$dynamic_routes && ($core_mhz ne "100" || $explore ne "0")} {
 error "Clock/implementation alternatives apply only to Standard"
}
set clock_period [format %.3f [expr {1000.0/$core_mhz}]]
set constraint [file join $root synthesis channelizer_clock.xdc]
if {$core_mhz ne "100"} {
 set constraint [file join $out probe_clock.xdc]
 set fp [open $constraint w]
 puts $fp [format {create_clock -name core_clk -period %s [get_ports clk]} $clock_period]
 close $fp
}
set fp [open probe_settings.rpt w]
puts $fp "core_clock_mhz=$core_mhz"
puts $fp "clock_period_ns=$clock_period"
puts $fp "post_place_phys_opt_explore=$explore"
close $fp
read_xdc $constraint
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
if {$explore} {
 phys_opt_design -directive Explore
 report_timing_summary -file timing_physopt.rpt
}
route_design
report_utilization -file utilization_routed.rpt
report_timing_summary -file timing_routed.rpt
report_timing -delay_type max -max_paths 24 -nworst 1 -file critical_paths_routed.rpt
report_drc -file drc_routed.rpt
write_checkpoint -force routed.dcp
foreach {delay check_label} {max setup min hold} {
 set paths [get_timing_paths -delay_type $delay -max_paths 1]
 if {[llength $paths]==0} {error "No constrained $check_label timing paths"}
 if {[get_property SLACK [lindex $paths 0]]<0} {error "$core_mhz MHz $check_label timing failed"}
}
