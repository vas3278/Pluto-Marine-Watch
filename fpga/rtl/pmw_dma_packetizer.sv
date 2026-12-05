// Fixed 32-byte records, little-endian AXI beats; TLAST each batch.
// One pending metric slot. Metrics cannot backpressure the core: sticky loss.
module pmw_dma_packetizer #(
 parameter integer RECORDS_PER_PACKET=256,
 CW=$clog2(RECORDS_PER_PACKET+1)
)(
 input wire clk,rst,
 input wire pcm_valid,
 output wire pcm_ready,
 input wire [6:0] pcm_channel,
 input wire [63:0] pcm_frame,
 input wire signed [15:0] pcm_data,
 input wire digital_valid,
 output wire digital_ready,
 input wire [6:0] digital_channel,
 input wire [63:0] digital_frame,
 input wire signed [23:0] digital_i,digital_q,
 input wire metric_valid,
 input wire [6:0] metric_channel,
 input wire [63:0] metric_frame,
 input wire [57:0] block_power_sum,noise_power_sum,
 input wire rx_active,event_start,event_end,gap_detected,
 input wire core_fault,
 output wire sticky_fault,
 output wire [63:0] m_axis_tdata,
 output wire [7:0] m_axis_tkeep,
 output wire m_axis_tvalid,m_axis_tlast,
 input wire m_axis_tready
);
 reg metric_pending,metric_overflow;
 reg [63:0] metric_word0,metric_word1,metric_word2,metric_word3;
 reg [63:0] words[0:3];
 reg [1:0] word_idx;
 reg occupied;
 reg [CW-1:0] packet_count;
 reg prefer_digital;
 wire record_done=occupied&&word_idx==3&&m_axis_tready;
 wire accept_metric=metric_valid||event_start||event_end||gap_detected;
 wire select_metric=!occupied&&metric_pending;
 wire select_pcm=!occupied&&!metric_pending&&pcm_valid&&(!digital_valid||!prefer_digital);
 wire select_digital=!occupied&&!metric_pending&&digital_valid&&(!pcm_valid||prefer_digital);
 assign pcm_ready=select_pcm;
 assign digital_ready=select_digital;
 assign sticky_fault=core_fault||metric_overflow;
 assign m_axis_tdata=words[word_idx];
 assign m_axis_tkeep=8'hff;
 assign m_axis_tvalid=occupied;
 assign m_axis_tlast=occupied&&word_idx==3&&packet_count==RECORDS_PER_PACKET-1;
 always @(posedge clk) begin
 if(rst) begin
 metric_pending<=0;metric_overflow<=0;occupied<=0;word_idx<=0;packet_count<=0;prefer_digital<=0;
 end else begin
 if(accept_metric) begin
 if(metric_pending&&!select_metric) metric_overflow<=1;
 else begin
 metric_pending<=1;
 metric_word0<={32'h31574d50,8'd1,8'd3,1'b0,metric_channel,3'b0,metric_valid,gap_detected,event_end,event_start,rx_active};
 metric_word1<=metric_frame;
 metric_word2<=metric_valid?{6'b0,block_power_sum}:64'd0;
 metric_word3<=metric_valid?{6'b0,noise_power_sum}:64'd0;
 end
 end else if(select_metric) metric_pending<=0;
 if(occupied&&m_axis_tready) begin
 if(record_done) begin
 occupied<=0;word_idx<=0;
 if(packet_count==RECORDS_PER_PACKET-1) packet_count<=0;
 else packet_count<=packet_count+1'b1;
 end else word_idx<=word_idx+1'b1;
 end
 if(select_metric) begin
 occupied<=1;word_idx<=0;
 words[0]<=metric_word0;words[1]<=metric_word1;words[2]<=metric_word2;words[3]<=metric_word3;
 end else if(select_pcm) begin
 occupied<=1;word_idx<=0;prefer_digital<=1;
 words[0]<={32'h31574d50,8'd1,8'd1,1'b0,pcm_channel,8'd0};
 words[1]<=pcm_frame;words[2]<={48'b0,pcm_data};words[3]<=0;
 end else if(select_digital) begin
 occupied<=1;word_idx<=0;prefer_digital<=0;
 words[0]<={32'h31574d50,8'd1,8'd2,1'b0,digital_channel,8'd0};
 words[1]<=digital_frame;words[2]<={16'b0,digital_q,digital_i};words[3]<=0;
 end
 end
 end
endmodule
