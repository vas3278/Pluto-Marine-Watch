// Compact PMW2 serializer. One complete record per AXI packet.
// Downstream fixed-size DMA aggregation is separate; TLAST is record boundary.
module pmw_dma_compact_axis #(parameter integer PACKED=0)(
 input wire clk,rst,
 input wire pcm_valid,
 output wire pcm_ready,
 input wire [6:0] pcm_channel,
 input wire [63:0] pcm_start,
 input wire [511:0] pcm_data,
 input wire iq_valid,
 output wire iq_ready,
 input wire [6:0] iq_channel,
 input wire [63:0] iq_start,
 input wire [1535:0] iq_data,
 input wire pcm_bank,iq_bank,
 input wire [63:0] pcm_word,iq_word,
 output wire pcm_read_en,iq_read_en,payload_bank,
 output wire [4:0] payload_word,
 input wire metric_valid,
 output wire metric_ready,
 input wire [6:0] metric_channel,
 input wire [63:0] metric_frame,
 input wire [4:0] metric_flags,
 input wire [57:0] metric_power,metric_noise,
 output wire [63:0] m_axis_tdata,
 output wire [7:0] m_axis_tkeep,
 output wire m_axis_tvalid,m_axis_tlast,
 input wire m_axis_tready
);
 reg occupied,prefer_iq;
 reg [1:0] record_kind;
 reg bank_reg;
 reg [127:0] metric_store;
 reg [4:0] beat_idx,last_idx;
 reg [1535:0] payload_store;
 reg [63:0] header_word,start_word;
 wire take_metric=!occupied&&metric_valid;
 wire take_pcm=!occupied&&!metric_valid&&pcm_valid&&(!iq_valid||!prefer_iq);
 wire take_iq=!occupied&&!metric_valid&&iq_valid&&(!pcm_valid||prefer_iq);
 assign metric_ready=take_metric;
 assign pcm_ready=take_pcm;
 assign iq_ready=take_iq;
 assign m_axis_tvalid=occupied;
 assign m_axis_tkeep=8'hff;
 assign m_axis_tlast=occupied&&beat_idx==last_idx;
 wire fetch=PACKED&&occupied&&m_axis_tready&&(beat_idx==0||(beat_idx>=2&&beat_idx<last_idx));
 assign pcm_read_en=fetch&&record_kind==1;
 assign iq_read_en=fetch&&record_kind==2;
 assign payload_bank=bank_reg;
 assign payload_word=beat_idx==0?5'd0:beat_idx-1'b1;
 assign m_axis_tdata=beat_idx==0?header_word:beat_idx==1?start_word:(PACKED ? (record_kind==1 ? pcm_word : record_kind==2 ? iq_word : beat_idx==2 ? metric_store[63:0] : metric_store[127:64])
                    : payload_store[(beat_idx-2)*64+:64]);
 always @(posedge clk) begin
 if(rst) begin
 occupied<=0;prefer_iq<=0;beat_idx<=0;last_idx<=0;
 end else begin
 if(occupied&&m_axis_tready) begin
 if(beat_idx==last_idx) begin occupied<=0;beat_idx<=0;end
 else beat_idx<=beat_idx+1'b1;
 end
 if(take_metric) begin
 occupied<=1;beat_idx<=0;last_idx<=3;
 header_word<={3'b0,metric_flags,8'd1,1'b0,metric_channel,8'd3,32'h32574d50};
 start_word<=metric_frame;
 record_kind<=3;
 if(PACKED) metric_store<={6'b0,metric_noise,6'b0,metric_power};
 else payload_store<={{1408{1'b0}},6'b0,metric_noise,6'b0,metric_power};
 end else if(take_pcm) begin
 occupied<=1;beat_idx<=0;last_idx<=9;prefer_iq<=1;
 header_word<={8'd0,8'd32,1'b0,pcm_channel,8'd1,32'h32574d50};
 start_word<=pcm_start;record_kind<=1;bank_reg<=pcm_bank;
 if(!PACKED) payload_store<={{1024{1'b0}},pcm_data};
 end else if(take_iq) begin
 occupied<=1;beat_idx<=0;last_idx<=25;prefer_iq<=0;
 header_word<={8'd0,8'd32,1'b0,iq_channel,8'd2,32'h32574d50};
 start_word<=iq_start;record_kind<=2;bank_reg<=iq_bank;
 if(!PACKED) payload_store<=iq_data;
 end
 end
 end
endmodule
