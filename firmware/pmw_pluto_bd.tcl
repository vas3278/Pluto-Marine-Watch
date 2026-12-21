# Add the generated profile and use a Verilog module-reference boundary
# (Vivado IP Integrator does not accept a SystemVerilog top as a module ref).
set pmw_dir [file dirname [file normalize [info script]]]
set pmw_sv [open [file join $pmw_dir pmw_pluto_rx.sv] r]
set pmw_wrapper [read $pmw_sv]
close $pmw_sv
set pmw_ports {clk rst adc_clk adc_valid adc_iq s_axi_awaddr s_axi_awvalid
  s_axi_awready s_axi_wdata s_axi_wstrb s_axi_wvalid s_axi_wready s_axi_bresp
  s_axi_bvalid s_axi_bready s_axi_araddr s_axi_arvalid s_axi_arready s_axi_rdata
  s_axi_rresp s_axi_rvalid s_axi_rready adc_armed adc_full adc_overflow m_axis_tdata
  m_axis_tkeep m_axis_tvalid m_axis_tlast m_axis_tready fault}
set pmw_map {}
foreach pin $pmw_ports {lappend pmw_map ".${pin}($pin)"}
if {[string first {receiver_inst(.*)} $pmw_wrapper] < 0} {error "Unexpected PMW wrapper"}
set pmw_v [file join $pmw_dir pmw_pluto_bd_wrapper.v]
set pmw_ch [open $pmw_v w]
puts -nonewline $pmw_ch [string map [list {receiver_inst(.*)} "receiver_inst([join $pmw_map ,])"] $pmw_wrapper]
close $pmw_ch
set pmw_sources {}
foreach sv [glob -directory $pmw_dir *.sv] {
  if {[file tail $sv] ne "pmw_pluto_rx.sv"} {lappend pmw_sources $sv}
}
add_files -norecurse [concat $pmw_sources $pmw_v]
# Module-reference scanning requires project members, not only include_dirs.
# These localparam headers belong to the wrapper scope; do not make them global.
foreach name {profile.vh receiver_profile.vh} {
  set header [file join $pmw_dir $name]
  if {![file isfile $header]} {error "Missing generated header $header"}
  add_files -fileset sources_1 -norecurse $header
  set project_header [get_files -quiet $header]
  if {[llength $project_header] != 1} {error "Header is not a project member: $header"}
  set_property FILE_TYPE {Verilog Header} $project_header
}
set pmw_include_dirs [get_property include_dirs [current_fileset]]
if {$pmw_dir ni $pmw_include_dirs} {lappend pmw_include_dirs $pmw_dir}
set_property include_dirs $pmw_include_dirs [current_fileset]
foreach mem {fir.mem twiddle.mem audio.mem} {
  set init [file join $pmw_dir $mem]
  if {![file isfile $init]} {error "Missing coefficient file $init"}
  add_files -norecurse $init
  set_property FILE_TYPE {Memory Initialization Files} [get_files $init]
}
update_compile_order -fileset sources_1
# Development-only extension of pinned ADI Pluto system_bd.tcl.
# Source after stock BD construction; add pmw_pluto_rx and RTL sources first.
# No Device Tree activation until Vivado validation and resource signoff.
if {[llength [get_bd_cells -quiet pmw_rx]] != 0} {error "PMW already added"}
foreach cell {sys_ps7 axi_ad9361 axi_ad9361_adc_dma axi_ad9361_dac_dma sys_concat_intc} {
  if {[llength [get_bd_cells -quiet $cell]] != 1} {error "unexpected stock BD: $cell"}
}
set pmw_xpm_libraries [get_property XPM_LIBRARIES [current_project]]
if {"XPM_MEMORY" ni $pmw_xpm_libraries} {
  set_property XPM_LIBRARIES [concat $pmw_xpm_libraries XPM_MEMORY] [current_project]
}
create_bd_cell -type module -reference pmw_pluto_rx pmw_rx
ad_connect sys_cpu_clk pmw_rx/clk
ad_connect sys_cpu_reset pmw_rx/rst
ad_connect axi_ad9361/l_clk pmw_rx/adc_clk
ad_ip_instance xlconcat pmw_iq_concat
ad_ip_parameter pmw_iq_concat CONFIG.NUM_PORTS 2
ad_ip_parameter pmw_iq_concat CONFIG.IN0_WIDTH 16
ad_ip_parameter pmw_iq_concat CONFIG.IN1_WIDTH 16
ad_connect axi_ad9361/adc_data_i0 pmw_iq_concat/In0
ad_connect axi_ad9361/adc_data_q0 pmw_iq_concat/In1
ad_connect pmw_iq_concat/dout pmw_rx/adc_iq
ad_ip_instance util_vector_logic pmw_valid_and [list C_OPERATION and C_SIZE 1]
ad_connect axi_ad9361/adc_valid_i0 pmw_valid_and/Op1
ad_connect axi_ad9361/adc_valid_q0 pmw_valid_and/Op2
ad_connect pmw_valid_and/Res pmw_rx/adc_valid
ad_ip_instance axi_dmac pmw_rx_dma
foreach {key value} {
  DMA_TYPE_SRC 1 DMA_TYPE_DEST 0 DMA_DATA_WIDTH_SRC 64 DMA_DATA_WIDTH_DEST 64
  CYCLIC 0 DMA_2D_TRANSFER 0 SYNC_TRANSFER_START 0 AXI_SLICE_SRC 0 AXI_SLICE_DEST 0
} {
  ad_ip_parameter pmw_rx_dma CONFIG.$key $value
}
ad_connect pmw_rx/m_axis pmw_rx_dma/s_axis
ad_connect sys_cpu_clk pmw_rx_dma/s_axis_aclk
ad_connect sys_cpu_clk pmw_rx_dma/m_dest_axi_aclk
ad_connect sys_cpu_resetn pmw_rx_dma/m_dest_axi_aresetn
ad_cpu_interconnect 0x43c10000 pmw_rx s_axi
ad_cpu_interconnect 0x7c450000 pmw_rx_dma
# HP0 has one master. Mirror stock Pluto's direct HP1 connection instead of
# creating an extra fabric interconnect (the ADI helper's initial call only
# attaches the PS side and otherwise leaves S00_AXI floating).
ad_ip_parameter sys_ps7 CONFIG.PCW_USE_S_AXI_HP0 {1}
ad_connect sys_cpu_clk sys_ps7/S_AXI_HP0_ACLK
ad_connect pmw_rx_dma/m_dest_axi sys_ps7/S_AXI_HP0
set pmw_hp0_dma_pin [get_bd_intf_pins -quiet pmw_rx_dma/m_dest_axi]
set pmw_hp0_ps_pin [get_bd_intf_pins -quiet sys_ps7/S_AXI_HP0]
if {[llength $pmw_hp0_dma_pin] != 1 || [llength $pmw_hp0_ps_pin] != 1} {
  error "PMW DMA or PS HP0 interface is missing"
}
set pmw_hp0_dma_net [get_bd_intf_nets -quiet -of_objects $pmw_hp0_dma_pin]
set pmw_hp0_ps_net [get_bd_intf_nets -quiet -of_objects $pmw_hp0_ps_pin]
if {[llength $pmw_hp0_dma_net] != 1 || $pmw_hp0_dma_net ne $pmw_hp0_ps_net} {
  error "PMW DMA destination is not connected directly to PS HP0"
}
set pmw_hp0_space [get_bd_addr_spaces pmw_rx_dma/m_dest_axi]
set pmw_hp0_ddr [get_bd_addr_segs sys_ps7/S_AXI_HP0/HP0_DDR_LOWOCM]
if {[llength $pmw_hp0_space] != 1 || [llength $pmw_hp0_ddr] != 1} {
  error "PMW DMA address space or PS HP0 DDR segment is missing"
}
create_bd_addr_seg -range 0x20000000 -offset 0x00000000 \
  $pmw_hp0_space $pmw_hp0_ddr SEG_sys_ps7_HP0_DDR_LOWOCM
ad_cpu_interrupt ps-10 mb-10 pmw_rx_dma/irq
validate_bd_design
save_bd_design

set ::pmw_bd_hook_complete 1
