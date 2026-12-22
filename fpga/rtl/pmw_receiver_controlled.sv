// Controlled receiver: AXI-Lite and DMA use clk, ADC uses adc_clk.
// Board integration must constrain clocks and keep DMA reset coordinated.
module pmw_receiver_controlled #(
 parameter integer N=512,SHIFT=8,CHANNELS=93,IQ_CHANNELS=3,PAGE_WORDS=1024,FIFO_AW=10,
 parameter integer DYNAMIC_ROUTES=0,
 parameter [N-1:0] MASK=0,DIGITAL_MASK=0,
 parameter [CHANNELS-1:0] DIGITAL_IDS=0,
 parameter [31:0] PROFILE_ID=32'h0,
 parameter COEFF_FILE="fir.mem",TWIDDLE_FILE="twiddle.mem",AUDIO_FILE="audio.mem"
)(
 input wire clk,rst,adc_clk,adc_valid,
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
 wire datapath_reset,run_enable,fault_latched,reset_ready,adc_enable,receiver_fault;
 wire [31:0] epoch_count;
 wire [63:0] stream_data;
 wire [7:0] stream_keep;
 wire stream_valid,stream_last;
 assign fault=fault_latched;
 assign m_axis_tdata=stream_data;
 assign m_axis_tkeep=stream_keep;
 assign m_axis_tvalid=run_enable && stream_valid;
 assign m_axis_tlast=stream_last;
 wire [7:0] route_count;
 wire [6:0] route_lookup_id;
 wire [$clog2(N)-1:0] route_lookup_bin;
 wire route_lookup_valid,route_lookup_digital;
 pmw_epoch_axil #(.DYNAMIC_ROUTES(DYNAMIC_ROUTES),.ROUTE_N(N),.ROUTE_CAPACITY(CHANNELS)) control_inst(
 .clk(clk),.rst(rst),
 .s_axi_awaddr(s_axi_awaddr),
 .s_axi_awvalid(s_axi_awvalid),
 .s_axi_awready(s_axi_awready),
 .s_axi_wdata(s_axi_wdata),
 .s_axi_wstrb(s_axi_wstrb),
 .s_axi_wvalid(s_axi_wvalid),
 .s_axi_wready(s_axi_wready),
 .s_axi_bresp(s_axi_bresp),
 .s_axi_bvalid(s_axi_bvalid),
 .s_axi_bready(s_axi_bready),
 .s_axi_araddr(s_axi_araddr),
 .s_axi_arvalid(s_axi_arvalid),
 .s_axi_arready(s_axi_arready),
 .s_axi_rdata(s_axi_rdata),
 .s_axi_rresp(s_axi_rresp),
 .s_axi_rvalid(s_axi_rvalid),
 .s_axi_rready(s_axi_rready),
 .datapath_fault(receiver_fault),.reset_ready(reset_ready),.profile_id(PROFILE_ID),
 .datapath_reset(datapath_reset),.run_enable(run_enable),.fault_latched(fault_latched),.epoch_count(epoch_count),
 .route_count(route_count),.route_lookup_id(route_lookup_id),.route_lookup_bin(route_lookup_bin),
 .route_lookup_valid(route_lookup_valid),.route_lookup_digital(route_lookup_digital));
 pmw_epoch_reset_cdc reset_inst(.clk(clk),.adc_clk(adc_clk),
 .reset_request(datapath_reset),.reset_ready(reset_ready),.adc_enable(adc_enable));
 pmw_receiver_cdc #(.N(N),.SHIFT(SHIFT),.CHANNELS(CHANNELS),.IQ_CHANNELS(IQ_CHANNELS),
 .PAGE_WORDS(PAGE_WORDS),.FIFO_AW(FIFO_AW),.MASK(MASK),.DIGITAL_MASK(DIGITAL_MASK),.DIGITAL_IDS(DIGITAL_IDS),.DYNAMIC_ROUTES(DYNAMIC_ROUTES),.SHARED_ADC_RESET(1),
 .COEFF_FILE(COEFF_FILE),.TWIDDLE_FILE(TWIDDLE_FILE),.AUDIO_FILE(AUDIO_FILE)) receiver_inst(
 .epoch_reset(datapath_reset),.adc_clk(adc_clk),.clk(clk),.adc_enable(adc_enable),
 .adc_valid(adc_valid),.adc_iq(adc_iq),
 .route_count(route_count),.route_lookup_id(route_lookup_id),.route_lookup_bin(route_lookup_bin),
 .route_lookup_valid(route_lookup_valid),.route_lookup_digital(route_lookup_digital),.adc_armed(adc_armed),.adc_full(adc_full),.adc_overflow(adc_overflow),
 .m_axis_tdata(stream_data),.m_axis_tkeep(stream_keep),.m_axis_tvalid(stream_valid),
 .m_axis_tlast(stream_last),.m_axis_tready(m_axis_tready && run_enable),.fault(receiver_fault));
endmodule
