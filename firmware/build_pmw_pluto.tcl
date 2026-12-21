# Run from the staged distribution using Vivado 2022.2 (batch mode).
proc pmw_bit_gate {} {
  # The pinned stock XDC names the PS FCLK0 processing clock clk_fpga_0.
  set core [get_clocks -quiet clk_fpga_0]
  if {[llength $core] != 1 || abs([get_property PERIOD $core]-10.0)>0.001} {
    error "Missing 100 MHz FCLK0 constraint; inspect the board clock reports."
  }
  foreach type {max min} {
    set p [get_timing_paths -delay_type $type -max_paths 1 -nworst 1]
    if {[llength $p] != 1} {error "Missing routed $type timing path"}
    set slack [get_property SLACK $p]
    if {![string is double -strict $slack] || $slack < 0} {
      error "Routed $type slack does not pass: $slack ns"
    }
  }
  set check [check_timing -return_string -override_defaults {no_clock unconstrained_internal_endpoints}]
  foreach issue {no_clock unconstrained_internal_endpoints} {
    if {![regexp [format {%s[[:space:]]+\(([0-9]+)\)} $issue] $check -> count] || $count != 0} {
      error "Routed check_timing failed or could not verify $issue. Review check_timing.rpt."
    }
  }
  if {[report_route_status -boolean_check ROUTED_FULLY] ne "1" ||
      [report_route_status -boolean_check ERRORS_IN_ROUTES] ne "0"} {
    error "Routing incomplete or erroneous; review route_status.rpt."
  }
  set bad [get_drc_violations -quiet -filter {SEVERITY == Error || SEVERITY == {Critical Warning}}]
  if {[llength $bad]} {error "Routed DRC failed: $bad"}
}
proc pmw_build {} {
  if {[version -short] ne "2022.2"} {error "Use Vivado 2022.2 with Zynq-7000 support."}
  set root [file dirname [file normalize [info script]]]
  set hdl [file join $root hdl]
  set board [file join $hdl projects pluto]
  set out [file join $root board_output]
  if {$::argc == 1 && [lindex $::argv 0] eq "--cdc-reviewed"} {
    set dcp [file join $out pmw_pluto_routed.dcp]
    foreach report {cdc.rpt clock_interaction.rpt timing_summary.rpt bus_skew.rpt} {
      if {![file isfile [file join $out $report]]} {error "Missing signoff report $report"}
    }
    open_checkpoint $dcp
    report_drc -file [file join $out drc.rpt]
    pmw_bit_gate
    write_bitstream [file join $out pmw_pluto.bit]
    return
  }
  if {$::argc != 0} {error "Only --cdc-reviewed is supported"}
  if {[file exists $out]} {error "Move or remove board_output before a fresh run."}
  foreach path [list $board/system_bd.tcl $board/pmw/pmw_pluto_bd.tcl $board/pmw/integration-manifest.json $root/BOARD_INPUT_MANIFEST.json] {
    if {![file isfile $path]} {error "Missing staged input: $path"}
  }
  file mkdir $out
  file copy $root/BOARD_INPUT_MANIFEST.json $out
  unset -nocomplain ::env(ADI_GHDL_DIR) ::env(ADI_IGNORE_VERSION_CHECK)
  set ::env(REQUIRED_VIVADO_VERSION) 2022.2
  set ::env(ADI_HDL_DIR) $hdl
  set ::env(ADI_DISABLE_MESSAGE_SUPPRESION) 1
  foreach ip {util_cdc util_axis_fifo axi_ad9361 axi_dmac axi_tdd util_pack/util_cpack2 util_pack/util_upack2} {
    cd [file join $hdl library $ip]
    set ipname [file tail $ip]
    uplevel #0 [list source [file join [pwd] ${ipname}_ip.tcl]]
    if {![file exists component.xml]} {error "ADI IP packaging did not produce component.xml for $ip"}
    catch {close_project}
  }
  cd $board
  uplevel #0 {source ../../scripts/adi_env.tcl}
  uplevel #0 {source $ad_hdl_dir/projects/scripts/adi_project_xilinx.tcl}
  uplevel #0 {source $ad_hdl_dir/projects/scripts/adi_board.tcl}
  uplevel #0 {adi_project_create pluto 0 {} xc7z010clg225-1}
  if {![info exists ::pmw_bd_hook_complete]} {error "PMW BD hook was not applied"}
  uplevel #0 {adi_project_files pluto [list system_top.v system_constr.xdc $ad_hdl_dir/library/common/ad_iobuf.v]}
  set_property is_enabled false [get_files *system_sys_ps7_0.xdc]
  set pmw_cdc_xdc [file join $out pmw_adc_gray.xdc]
  set pmw_xdc_ch [open $pmw_cdc_xdc w]
  puts -nonewline $pmw_xdc_ch {# Bound only the asynchronous Gray-pointer data paths. Do not blanket-cut clocks.
# 10 ns is the faster of the pinned stock RX (16.27 ns) and FCLK0 (10 ns).
foreach {gray first_stage} {wr_gray wr_sync1 rd_gray rd_sync1} {
  set src [get_cells -quiet -hierarchical -filter [format {NAME =~ *pmw_rx*/*/%s_reg*} $gray]]
  set dst [get_cells -quiet -hierarchical -filter [format {NAME =~ *pmw_rx*/*/%s_reg*} $first_stage]]
  if {[llength $src] != 11 || [llength $dst] != 11} {
    error "PMW Gray CDC $gray->$first_stage: expected 11 retained flops on each side"
  }
  set src_q [get_pins -of_objects $src -filter {REF_PIN_NAME == Q}]
  set dst_d [get_pins -of_objects $dst -filter {REF_PIN_NAME == D}]
  if {[llength $src_q] != 11 || [llength $dst_d] != 11} {
    error "PMW Gray CDC $gray->$first_stage: missing Q/D endpoints"
  }
  set_max_delay -datapath_only -from $src_q -to $dst_d 10.0
  set_bus_skew -from $src_q -to $dst_d 10.0
}
}
  close $pmw_xdc_ch
  add_files -fileset constrs_1 -norecurse $pmw_cdc_xdc
  set pmw_xdc_file [get_files $pmw_cdc_xdc]
  set_property USED_IN_SYNTHESIS false $pmw_xdc_file
  set_property PROCESSING_ORDER LATE $pmw_xdc_file
  launch_runs impl_1 -to_step route_design -jobs 4
  wait_on_run impl_1
  if {![string match "route_design Complete*" [get_property STATUS [get_runs impl_1]]]} {
    error "Implementation did not finish routing; inspect hdl/projects/pluto/pluto.runs."
  }
  open_run impl_1
  write_checkpoint [file join $out pmw_pluto_routed.dcp]
  report_timing_summary -report_unconstrained -file [file join $out timing_summary.rpt]
  check_timing -verbose -file [file join $out check_timing.rpt]
  report_route_status -file [file join $out route_status.rpt]
  report_drc -file [file join $out drc.rpt]
  report_utilization -file [file join $out utilization.rpt]
  report_clocks -file [file join $out clocks.rpt]
  report_clock_interaction -file [file join $out clock_interaction.rpt]
  report_bus_skew -file [file join $out bus_skew.rpt]
  report_cdc -details -file [file join $out cdc.rpt]
  pmw_bit_gate
  # Treat CDC review as signoff, not a blanket exception. The first run always
  # produces reports/checkpoint without emitting a potentially unsafe image.
  puts "Route/setup/hold/clock coverage/DRC gates passed. Review board_output CDC and clock interaction before bit generation."
}
if {![info exists ::pmw_test_only]} {
  # vivado.bat can return 0 after a Tcl error. Write the actual gate status
  # independently, using an absolute path because ADI scripts change cwd.
  set pmw_status_file [file join [file dirname [file normalize [info script]]] pmw_board_tcl_status.txt]
  set pmw_rc 0
  if {[catch {pmw_build} why options]} {
    puts stderr [dict get $options -errorinfo]
    set pmw_rc 1
  }
  set pmw_status [open $pmw_status_file w]
  puts $pmw_status $pmw_rc
  close $pmw_status
  exit $pmw_rc
}
