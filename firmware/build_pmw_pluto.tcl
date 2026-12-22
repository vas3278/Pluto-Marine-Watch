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
# The run hooks execute in separate Vivado processes. Emit a guarded,
# self-contained diagnostic command without changing synthesis or optimization.
proc pmw_emit_ram_report {channel report} {
  puts $channel [list set pmw_ram_report_file $report]
  puts $channel {
    if {[catch {report_ram_utilization -include_lutram -file $pmw_ram_report_file} pmw_ram_error]} {
      puts "RAM utilization diagnostic unavailable: $pmw_ram_error"
      set pmw_ram_note [open "${pmw_ram_report_file}.error.txt" w]
      puts $pmw_ram_note $pmw_ram_error
      close $pmw_ram_note
    }
  }
}
# Match exact cell-name suffixes, including literal square brackets.
# No wildcard endpoint is ever passed to a timing exception.
proc pmw_cdc_cell {all_cells tail} {
  set matches {}
  set tail_parts [split $tail /]
  foreach item $all_cells {
    set parts [split [get_property NAME $item] /]
    if {[lrange $parts end-[expr {[llength $tail_parts]-1}] end] eq $tail_parts} {
      lappend matches $item
    }
  }
  if {[llength $matches] != 1} {error "PMW CDC: expected exactly one cell for $tail, got $matches"}
  return [lindex $matches 0]
}
proc pmw_cdc_pin {cell ref_pin} {
  set pins [get_pins -quiet -of_objects $cell -filter [format {REF_PIN_NAME == %s} $ref_pin]]
  if {[llength $pins] != 1} {error "PMW CDC: expected exactly one $ref_pin pin on $cell"}
  return [lindex $pins 0]
}
proc pmw_cdc_clock_check {cell expected} {
  set c [get_clocks -quiet -of_objects [pmw_cdc_pin $cell C]]
  if {[llength $c] != 1 || [get_property NAME $c] ne $expected} {
    error "PMW CDC: $cell must have exactly the clock $expected; got $c"
  }
}
proc pmw_exact_cdc {audit_file} {
  set cells [get_cells -quiet -hierarchical -filter {NAME =~ */pmw_rx/inst/*}]
  set audit [open $audit_file w]
  puts $audit "Area05 first-stage single-bit CDC: 10 ns datapath; raw epoch assertion only to hold synchronizer PRE pins"
  foreach {from_tail to_tail from_clock to_clock ref_pin} {
    {reset_inst/request_token_reg}      {reset_inst/request_token_sync_reg[0]} clk_fpga_0 rx_clk D
    {reset_inst/adc_reset_ack_reg}      {reset_inst/ack_sync_reg[0]}            rx_clk clk_fpga_0 D
    {receiver_inst/epoch_failed_reg}    {receiver_inst/fault_sync_reg[0]}       clk_fpga_0 rx_clk D
    {fifo_inst/core_reset_pipe_reg[1]}  {fifo_inst/core_up_sync_reg[0]}         clk_fpga_0 rx_clk D
    {reset_inst/hold_sync_reg[1]}       {fifo_inst/adc_up_sync_reg[0]}          rx_clk clk_fpga_0 D
    {fifo_inst/adc_overflow_reg}        {fifo_inst/overflow_sync_reg[0]}        rx_clk clk_fpga_0 D
    {control_inst/core_inst/run_enable_reg} {reset_inst/hold_sync_reg[0]}      clk_fpga_0 rx_clk PRE
    {control_inst/core_inst/run_enable_reg} {reset_inst/hold_sync_reg[1]}      clk_fpga_0 rx_clk PRE
  } {
    set dst [pmw_cdc_cell $cells $to_tail]
    pmw_cdc_clock_check $dst $to_clock
    if {![string is true -strict [get_property ASYNC_REG $dst]]} {
      error "PMW CDC: destination lacks ASYNC_REG: $dst"
    }
    set sink [pmw_cdc_pin $dst $ref_pin]
    # Permit the RTL's single-source combinational inversion. A raw reset
    # source may be replicated by synthesis; require its exact driver role.
    set drivers [all_fanin -flat -startpoints_only -only_cells -to $sink]
    if {[llength $drivers] != 1} {
      error "PMW CDC: unexpected startpoints for $sink: $drivers (expected one $from_tail)"
    }
    set src [lindex $drivers 0]
    set source_name [get_property NAME $src]
    if {$ref_pin eq "D"} {
      set expected_src [pmw_cdc_cell $cells $from_tail]
      if {$source_name ne [get_property NAME $expected_src]} {
        error "PMW CDC: unexpected startpoints for $sink: $drivers (expected $expected_src)"
      }
    } elseif {![regexp {/pmw_rx/inst/.*/control_inst/core_inst/run_enable_reg(_replica(_[0-9]+)?)?$} $source_name]} {
      error "PMW CDC: unexpected run_enable source for $sink: $source_name"
    }
    pmw_cdc_clock_check $src $from_clock
    if {$ref_pin eq "D"} {
      set_max_delay -datapath_only -from $src -to $sink 10.0
      puts $audit "max_delay 10.0 ns $from_clock -> $to_clock: $src -> $sink"
    } else {
      # Async assertion is intentional only at the two preset pins of
      # the local ADC reset synchronizer. Its Q-to-D release stays timed.
      set_false_path -from $src -to $sink
      puts $audit "async reset preset only $from_clock -> $to_clock: $src -> $sink"
    }
  }
  close $audit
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
  foreach ip {util_cdc util_axis_fifo axi_ad9361 axi_dmac} {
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
  # These unmanaged Tcl hooks execute with the linked implementation netlist.
  # A regular managed XDC does not support foreach/if Tcl control flow.
  set pre_opt [file join $out pmw_pre_opt.tcl]
  set ch [open $pre_opt w]
  puts $ch [list report_utilization -hierarchical -hierarchical_depth 12 -file [file join $out utilization_linked.rpt]]
  pmw_emit_ram_report $ch [file join $out pmw_ram_linked.rpt]
  puts $ch {
    # Bound asynchronous Gray data paths without blanket clock exceptions.
    # 10 ns is the faster of the pinned stock RX (16.27 ns) and FCLK0 (10 ns).
    foreach first_stage {wr_sync1 rd_sync1} {
      set dst [get_cells -quiet -hierarchical -filter [format {NAME =~ *pmw_rx*/*/%s_reg*} $first_stage]]
      if {[llength $dst] != 11} {
        error "PMW Gray CDC $first_stage: expected 11 retained synchronizer flops"
      }
      set dst_d [get_pins -of_objects $dst -filter {REF_PIN_NAME == D}]
      if {[llength $dst_d] != 11} {error "PMW Gray CDC $first_stage: missing D endpoints"}
      # Follow physical drivers rather than relying on a source name: the
      # identical Gray and binary MSB can be merged in synthesis.
      set src_q {}
      foreach dp $dst_d {
        set net [get_nets -segments -of_objects $dp]
        set q [get_pins -leaf -of_objects $net -filter {DIRECTION == OUT && REF_PIN_NAME == Q}]
        if {[llength $q] != 1 || ![string match *pmw_rx* $q]} {
          error "PMW Gray CDC $first_stage: missing unique PMW flop driver of $dp"
        }
        lappend src_q $q
      }
      if {[llength [lsort -unique $src_q]] != 11} {
        error "PMW Gray CDC $first_stage: expected 11 independent source flops"
      }
      # Vivado resolves sequential cells to legal timing endpoints (UG903
      # Gray bus example). Starting from a Q pin causes path segmentation.
      set src_cells [get_cells -of_objects $src_q]
      if {[llength [lsort -unique $src_cells]] != 11 ||
          [llength [lsort -unique $dst]] != 11} {
        error "PMW Gray CDC $first_stage: expected 11 unique flops on both sides"
      }
      set_max_delay -datapath_only -from $src_cells -to $dst 10.0
      set_bus_skew -from $src_cells -to $dst 10.0
    }
  }
  foreach helper {pmw_cdc_cell pmw_cdc_pin pmw_cdc_clock_check pmw_exact_cdc} {
    puts $ch [list proc $helper [info args $helper] [info body $helper]]
  }
  puts $ch [list pmw_exact_cdc [file join $out pmw_cdc_exceptions.rpt]]
  close $ch
  set post_opt [file join $out pmw_post_opt.tcl]
  set ch [open $post_opt w]
  puts $ch [list report_utilization -hierarchical -hierarchical_depth 12 -file [file join $out utilization_optimized.rpt]]
  pmw_emit_ram_report $ch [file join $out pmw_ram_optimized.rpt]
  close $ch
  set_property STEPS.OPT_DESIGN.TCL.PRE $pre_opt [get_runs impl_1]
  set_property STEPS.OPT_DESIGN.TCL.POST $post_opt [get_runs impl_1]
  launch_runs impl_1 -to_step route_design -jobs 4
  wait_on_run impl_1
  if {![string match "route_design Complete*" [get_property STATUS [get_runs impl_1]]]} {
    error "Implementation did not finish routing; inspect hdl/projects/pluto/pluto.runs."
  }
  open_run impl_1
  write_checkpoint [file join $out pmw_pluto_routed.dcp]
  report_timing_summary -report_unconstrained -file [file join $out timing_summary.rpt]
  check_timing -verbose -file [file join $out check_timing.rpt]
  report_timing -delay_type min_max -max_paths 100 -file [file join $out timing_paths_top.rpt]
  foreach {from to label} {rx_clk clk_fpga_0 adc_to_core clk_fpga_0 rx_clk core_to_adc clk_fpga_0 clk_fpga_0 core_only} {
    set from_obj [get_clocks -quiet $from]
    set to_obj [get_clocks -quiet $to]
    if {[llength $from_obj] != 1 || [llength $to_obj] != 1} {
      error "Missing expected routed CDC clocks $from -> $to"
    }
    report_timing -from $from_obj -to $to_obj -delay_type min_max -max_paths 100 \
      -file [file join $out timing_paths_${label}.rpt]
  }
  report_high_fanout_nets -max_nets 100 -file [file join $out high_fanout.rpt]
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
