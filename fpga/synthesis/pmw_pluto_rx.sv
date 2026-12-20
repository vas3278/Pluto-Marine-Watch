// Vivado module-reference wrapper; generated profile headers must be on include path.
module pmw_pluto_rx(

 (* X_INTERFACE_INFO="xilinx.com:signal:clock:1.0 clk CLK", X_INTERFACE_PARAMETER="ASSOCIATED_BUSIF s_axi:m_axis, ASSOCIATED_RESET rst, FREQ_HZ 100000000" *) input wire clk,
 (* X_INTERFACE_INFO="xilinx.com:signal:reset:1.0 rst RST", X_INTERFACE_PARAMETER="POLARITY ACTIVE_HIGH" *) input wire rst,
 input wire adc_clk,adc_valid,
 input wire [31:0] adc_iq,
 input wire [4:0] s_axi_awaddr,
 input wire s_axi_awvalid,
 output wire s_axi_awready,
 input wire [31:0] s_axi_wdata,
 input wire [3:0] s_axi_wstrb,
 input wire s_axi_wvalid,
 output wire s_axi_wready,
 output wire [1:0] s_axi_bresp,
 output wire s_axi_bvalid,
 input wire s_axi_bready,
 input wire [4:0] s_axi_araddr,
 input wire s_axi_arvalid,
 output wire s_axi_arready,
 output wire [31:0] s_axi_rdata,
 output wire [1:0] s_axi_rresp,
 output wire s_axi_rvalid,
 input wire s_axi_rready,
 output wire adc_armed,adc_full,adc_overflow,
 output wire [63:0] m_axis_tdata,
 output wire [7:0] m_axis_tkeep,
 output wire m_axis_tvalid,m_axis_tlast,
 input wire m_axis_tready,
 output wire fault
);
 `include "profile.vh"
 `include "receiver_profile.vh"
 pmw_receiver_controlled #(.N(N),.SHIFT(SHIFT),.CHANNELS(CHANNELS),.IQ_CHANNELS(IQ_CHANNELS),
 .MASK(MASK),.DIGITAL_MASK(DIGITAL_MASK),.DIGITAL_IDS(DIGITAL_IDS),.DYNAMIC_ROUTES(DYNAMIC_ROUTES),.PROFILE_ID(PMW_PROFILE_ID)) receiver_inst(.*);
endmodule
