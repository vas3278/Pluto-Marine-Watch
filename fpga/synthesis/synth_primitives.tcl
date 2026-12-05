# Standalone primitive synthesis, NOT the complete Pluto design.
# vivado -mode batch -source fpga/synthesis/synth_primitives.tcl -tclargs pmw_fft_butterfly
set top [lindex $argv 0]
if {$top ni {pmw_fft_butterfly pmw_fir_mac}} {error "Specify pmw_fft_butterfly or pmw_fir_mac"}
set root [file normalize [file join [file dirname [info script]] ..]]
set out [file join $root synthesis reports $top]
file mkdir $out
read_verilog -sv [file join $root rtl $top.sv]
synth_design -top $top -part xc7z010clg225-1
create_clock -period 10.000 [get_ports clk]
report_utilization -file [file join $out utilization.rpt]
report_timing_summary -file [file join $out timing.rpt]
write_checkpoint -force [file join $out synthesized.dcp]
