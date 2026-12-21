// Board-independent full receiver datapath. ADC samples must already be in clk domain.
// Reset must be coordinated with the DMA reader. Fault is sticky until reset.
module pmw_receiver_dma #(
 parameter integer N=512,SHIFT=8,CHANNELS=93,IQ_CHANNELS=3,PAGE_WORDS=1024,
 parameter integer DYNAMIC_ROUTES=0,
 parameter [N-1:0] MASK=0,DIGITAL_MASK=0,
 parameter [CHANNELS-1:0] DIGITAL_IDS=0,
 parameter COEFF_FILE="fir.mem",TWIDDLE_FILE="twiddle.mem",AUDIO_FILE="audio.mem"
)(
 input wire clk,rst,adc_valid,input_fault,
 input wire [31:0] adc_iq,
 input wire [7:0] route_count,
 output wire [6:0] route_lookup_id,
 input wire [$clog2(N)-1:0] route_lookup_bin,
 input wire route_lookup_valid,route_lookup_digital,
 output wire [63:0] m_axis_tdata,
 output wire [7:0] m_axis_tkeep,
 output wire m_axis_tvalid,m_axis_tlast,
 input wire m_axis_tready,
 output wire fault
);
 wire pcm_ready,digital_ready,pcm_valid,digital_valid,metric_valid;
 wire [6:0] pcm_channel,digital_channel,metric_channel;
 wire [63:0] pcm_frame,digital_frame,metric_frame;
 wire signed [15:0] pcm_data;
 wire signed [23:0] digital_i,digital_q;
 wire [57:0] block_power_sum,noise_power_sum;
 wire rx_active,event_start,event_end,gap_detected,core_fault,transport_fault,page_fault;
 wire [63:0] compact_data;
 wire [7:0] compact_keep;
 wire compact_valid,compact_ready,compact_last;
 assign fault=input_fault||core_fault||transport_fault||page_fault;
 pmw_receiver_core #(.N(N),.SHIFT(SHIFT),.CHANNELS(CHANNELS),.MASK(MASK),.DYNAMIC_ROUTES(DYNAMIC_ROUTES),
 .DIGITAL_MASK(DIGITAL_MASK),.COEFF_FILE(COEFF_FILE),.TWIDDLE_FILE(TWIDDLE_FILE),.AUDIO_FILE(AUDIO_FILE)) core_inst(
 .clk(clk),.rst(rst),.adc_valid(adc_valid),.adc_iq(adc_iq),
 .route_count(route_count),.route_lookup_id(route_lookup_id),.route_lookup_bin(route_lookup_bin),
 .route_lookup_valid(route_lookup_valid),.route_lookup_digital(route_lookup_digital),
 .pcm_ready(pcm_ready),.digital_ready(digital_ready),.pcm_valid(pcm_valid),
 .digital_valid(digital_valid),.metric_valid(metric_valid),
 .pcm_channel(pcm_channel),.digital_channel(digital_channel),.metric_channel(metric_channel),
 .pcm_frame(pcm_frame),.digital_frame(digital_frame),.metric_frame(metric_frame),
 .pcm_data(pcm_data),.digital_i(digital_i),.digital_q(digital_q),
 .block_power_sum(block_power_sum),.noise_power_sum(noise_power_sum),
 .rx_active(rx_active),.event_start(event_start),.event_end(event_end),
 .gap_detected(gap_detected),.fault(core_fault));
 wire collector_valid,collector_ready;
 wire [6:0] collector_channel;
 wire [63:0] collector_frame;
 wire [23:0] collector_i,collector_q;
 generate if(DYNAMIC_ROUTES) begin: iq_ready_cut
   pmw_iq_elastic #(.WIDTH(119)) iq_queue(
     .clk(clk),.rst(rst),
     .in_valid(digital_valid),.in_ready(digital_ready),
     .in_data({digital_channel,digital_frame,digital_i,digital_q}),
     .out_valid(collector_valid),.out_ready(collector_ready),
     .out_data({collector_channel,collector_frame,collector_i,collector_q}));
 end else begin: iq_bypass
   assign digital_ready=collector_ready;
   assign collector_valid=digital_valid;
   assign {collector_channel,collector_frame,collector_i,collector_q}=
          {digital_channel,digital_frame,digital_i,digital_q};
 end endgenerate
 wire pcm_dma_valid,pcm_dma_ready;
 wire [6:0] pcm_dma_channel;
 wire [63:0] pcm_dma_frame;
 wire [15:0] pcm_dma_data;
 generate if(DYNAMIC_ROUTES) begin: pcm_ready_cut
   // Carry timestamp and channel with the sample. The DMA ordinal advances
   // on its own consumption handshake, not on enqueue from the FIR.
   pmw_iq_elastic #(.WIDTH(87)) pcm_queue(
     .clk(clk),.rst(rst),
     .in_valid(pcm_valid),.in_ready(pcm_ready),
     .in_data({pcm_channel,pcm_frame,pcm_data}),
     .out_valid(pcm_dma_valid),.out_ready(pcm_dma_ready),
     .out_data({pcm_dma_channel,pcm_dma_frame,pcm_dma_data}));
 end else begin: pcm_bypass
   assign pcm_ready=pcm_dma_ready;
   assign pcm_dma_valid=pcm_valid;
   assign {pcm_dma_channel,pcm_dma_frame,pcm_dma_data}=
          {pcm_channel,pcm_frame,pcm_data};
 end endgenerate
 pmw_dma_compact_transport #(.CHANNELS(CHANNELS),.IQ_CHANNELS(IQ_CHANNELS),.HOP(N/2),
 .DIGITAL_IDS(DIGITAL_IDS),.DYNAMIC_ROUTES(DYNAMIC_ROUTES)) transport_inst(
 .clk(clk),.rst(rst),.core_fault(core_fault||input_fault),
 .pcm_ready(pcm_dma_ready),.digital_ready(collector_ready),.pcm_valid(pcm_dma_valid),
 .digital_valid(collector_valid),.metric_valid(metric_valid),
 .pcm_channel(pcm_dma_channel),.digital_channel(collector_channel),.metric_channel(metric_channel),
 .pcm_frame(pcm_dma_frame),.digital_frame(collector_frame),.metric_frame(metric_frame),
 .pcm_data(pcm_dma_data),.digital_i(collector_i),.digital_q(collector_q),
 .block_power_sum(block_power_sum),.noise_power_sum(noise_power_sum),
 .rx_active(rx_active),.event_start(event_start),.event_end(event_end),.gap_detected(gap_detected),
 .sticky_fault(transport_fault),.m_axis_tdata(compact_data),.m_axis_tkeep(compact_keep),
 .m_axis_tvalid(compact_valid),.m_axis_tlast(compact_last),.m_axis_tready(compact_ready));
 pmw_dma_page_axis #(.PAGE_WORDS(PAGE_WORDS)) page_inst(
 .clk(clk),.rst(rst),.core_fault(transport_fault||input_fault),
 .s_axis_tdata(compact_data),.s_axis_tvalid(compact_valid),.s_axis_tlast(compact_last),
 .s_axis_tready(compact_ready),.m_axis_tdata(m_axis_tdata),.m_axis_tkeep(m_axis_tkeep),
 .m_axis_tvalid(m_axis_tvalid),.m_axis_tlast(m_axis_tlast),.m_axis_tready(m_axis_tready),
 .sticky_fault(page_fault));
endmodule

// Two entries without a combinational downstream-to-upstream ready path.
// When full, an accepted output leaves one bubble on the input side.
module pmw_iq_elastic #(parameter integer WIDTH=119)(
 input wire clk,rst,in_valid,out_ready,
 output wire in_ready,out_valid,
 input wire [WIDTH-1:0] in_data,
 output reg [WIDTH-1:0] out_data
);
 reg [WIDTH-1:0] spill;
 reg head_valid,spill_valid;
 assign in_ready=!rst&&!spill_valid;
 assign out_valid=!rst&&head_valid;
 wire push=in_valid&&in_ready;
 wire pop=out_valid&&out_ready;
 always @(posedge clk) begin
   if(rst) begin
     head_valid<=0;spill_valid<=0;
   end else if(pop&&spill_valid) begin
     out_data<=spill;spill_valid<=0;
   end else if(push&&(!head_valid||pop)) begin
     out_data<=in_data;head_valid<=1;
   end else if(push) begin
     spill<=in_data;spill_valid<=1;
   end else if(pop) begin
     head_valid<=0;
   end
 end
endmodule
