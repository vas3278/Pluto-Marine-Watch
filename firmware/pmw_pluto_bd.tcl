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
ad_mem_hp0_interconnect sys_cpu_clk pmw_rx_dma/m_dest_axi
ad_cpu_interrupt ps-10 mb-10 pmw_rx_dma/irq
validate_bd_design
save_bd_design
