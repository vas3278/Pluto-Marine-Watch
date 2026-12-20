// Standalone synthesis target; not a Pluto board-level bitstream.
// Standard exposes the runtime AXI interface so synthesis retains the route
// bank, datapath and epoch logic. The ADC and core clocks are tied here only.
module pmw_receiver_synth(
 input wire clk,rst,adc_valid,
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
 output wire [63:0] m_axis_tdata,
 output wire [7:0] m_axis_tkeep,
 output wire m_axis_tvalid,m_axis_tlast,
 input wire m_axis_tready,
 output wire fault
);
 `include "profile.vh"
 `include "receiver_profile.vh"
 generate if(DYNAMIC_ROUTES) begin: routed
   pmw_receiver_controlled #(.N(N),.SHIFT(SHIFT),.CHANNELS(CHANNELS),.IQ_CHANNELS(IQ_CHANNELS),
   .DYNAMIC_ROUTES(DYNAMIC_ROUTES),.PROFILE_ID(PMW_PROFILE_ID)) receiver_inst(
   .adc_clk(clk),.adc_armed(),.adc_full(),.adc_overflow(),.*);
 end else begin: fixed_layout
   assign {s_axi_awready,s_axi_wready,s_axi_bresp,s_axi_bvalid,
           s_axi_arready,s_axi_rdata,s_axi_rresp,s_axi_rvalid}=0;
   pmw_receiver_dma #(.N(N),.SHIFT(SHIFT),.CHANNELS(CHANNELS),.IQ_CHANNELS(IQ_CHANNELS),
   .MASK(MASK),.DIGITAL_MASK(DIGITAL_MASK),.DIGITAL_IDS(DIGITAL_IDS)) receiver_inst(
   .input_fault(1'b0),.route_count(8'd0),.route_lookup_id(),.route_lookup_bin({$clog2(N){1'b0}}),
   .route_lookup_valid(1'b0),.route_lookup_digital(1'b0),.*);
 end endgenerate
endmodule
