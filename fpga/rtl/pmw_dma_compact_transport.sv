// Board-independent compact transport. Dense route IDs are preserved on wire.
// DIGITAL_IDS selects digital routes in the global dense channel numbering.
module pmw_dma_compact_transport #(
 parameter integer CHANNELS=93,HOP=256,IQ_CHANNELS=3,METRIC_DEPTH=128,DYNAMIC_ROUTES=0,
 parameter [CHANNELS-1:0] DIGITAL_IDS=0,
 parameter integer LOW_AREA=DYNAMIC_ROUTES,
 parameter integer PACKED_DMA=DYNAMIC_ROUTES&&LOW_AREA
)(
 input wire clk,rst,core_fault,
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
 output wire sticky_fault,
 output wire [63:0] m_axis_tdata,
 output wire [7:0] m_axis_tkeep,
 output wire m_axis_tvalid,m_axis_tlast,
 input wire m_axis_tready
);
 localparam integer MW=$clog2(METRIC_DEPTH);
 function automatic [6:0] digital_rank(input integer route_idx);
 integer rank_idx;
 begin
 digital_rank=0;
 for(rank_idx=0;rank_idx<CHANNELS;rank_idx=rank_idx+1)
 if(rank_idx<route_idx&&DIGITAL_IDS[rank_idx]) digital_rank=digital_rank+1'b1;
 end
 endfunction
 function automatic [6:0] global_route(input integer rank_value);
 integer route_idx,rank_idx;
 begin
 global_route=0;rank_idx=0;
 for(route_idx=0;route_idx<CHANNELS;route_idx=route_idx+1)
 if(DIGITAL_IDS[route_idx]) begin
 if(rank_idx==rank_value) global_route=route_idx;
 rank_idx=rank_idx+1;
 end
 end
 endfunction
 // The runtime map validates uniqueness/kind before the receiver starts;
 // the receiver routes each accepted bin to exactly one kind. Both collectors
 // use the dense ID directly instead of a live rank/popcount table.
 wire pcm_ok=pcm_channel<CHANNELS&&(DYNAMIC_ROUTES||!DIGITAL_IDS[pcm_channel]);
 wire iq_ok=digital_channel<CHANNELS&&(DYNAMIC_ROUTES||DIGITAL_IDS[digital_channel]);
 // PCM arrives in ordinal order and the actual frame tag is still checked
 // below. Don't feed a duplicate local counter back into the block writer.
 localparam integer IMPLICIT_PCM_INDEX=DYNAMIC_ROUTES && LOW_AREA;
 wire [6:0] iq_collect_channel=DYNAMIC_ROUTES?digital_channel:digital_rank(digital_channel);
 reg [63:0] pcm_ordinal[0:CHANNELS-1];
 reg [63:0] expected_frame[0:CHANNELS-1];
 reg [4:0] pcm_phase[0:CHANNELS-1];
 reg [CHANNELS-1:0] pcm_seen;
 reg timestamp_fault,metric_overflow;
 integer reset_idx;
 wire [63:0] ordinal_now=(!IMPLICIT_PCM_INDEX&&pcm_seen[pcm_channel])?pcm_ordinal[pcm_channel]:64'd0;
 wire [63:0] frame_now=pcm_seen[pcm_channel]?expected_frame[pcm_channel]:0;
 wire [4:0] phase_now=pcm_seen[pcm_channel]?pcm_phase[pcm_channel]:0;
 // Standard's HOP=256 preserves the low eight bits. After dropping
 // those bits, add 3 or 4 in the low word and compute both upper
 // carries directly from the old words, not from either partial sum.
 function automatic [63:0] advance_standard_pcm_frame(input [63:0] current,input four_hops);
   reg carry24,carry44;
   begin
     // The low 16-bit word must be >= 0xfffc for +4 or >= 0xfffd for +3.
     carry24=(&current[23:10])&&(four_hops||(|current[9:8]));
     carry44=carry24&&(&current[43:24]);
     advance_standard_pcm_frame[7:0]=current[7:0];
     advance_standard_pcm_frame[23:8]=current[23:8]+(four_hops?16'd4:16'd3);
     advance_standard_pcm_frame[43:24]=current[43:24]+{19'd0,carry24};
     advance_standard_pcm_frame[63:44]=current[63:44]+{19'd0,carry44};
   end
 endfunction
 wire pcm_collect_ready,iq_collect_ready,pcm_fault,iq_fault;
 wire pcm_block_valid,pcm_block_ready,iq_block_valid,iq_block_ready;
 wire [6:0] pcm_block_channel,iq_block_rank;
 wire [63:0] pcm_block_start,iq_block_start;
 wire [511:0] pcm_block_data;
 wire [1535:0] iq_block_data;
 assign pcm_ready=pcm_ok&&pcm_collect_ready;
 assign digital_ready=iq_ok&&iq_collect_ready;
 assign sticky_fault=core_fault||pcm_fault||iq_fault||timestamp_fault||metric_overflow;
 always @(posedge clk) begin
 if(rst) begin
 pcm_seen<=0;timestamp_fault<=0;
 end else begin
 if((pcm_valid&&!pcm_ok)||(digital_valid&&!iq_ok)) timestamp_fault<=1;
 if(digital_valid&&digital_ready&&digital_frame%HOP!=0) timestamp_fault<=1;
 if(pcm_valid&&pcm_ready) begin
 if(pcm_frame!=frame_now) timestamp_fault<=1;
 pcm_seen[pcm_channel]<=1;
 if(!IMPLICIT_PCM_INDEX) pcm_ordinal[pcm_channel]<=ordinal_now+1'b1;
 // floor(n*25/8) has increments 3,3,3,3,3,3,3,4.
 if(IMPLICIT_PCM_INDEX&&HOP==256)
   expected_frame[pcm_channel]<=advance_standard_pcm_frame(frame_now,phase_now==7);
 else
   expected_frame[pcm_channel]<=frame_now+(phase_now==7?4*HOP:3*HOP);
 pcm_phase[pcm_channel]<=phase_now==7?0:phase_now+1'b1;
 end
 end
 end
 wire pcm_bank,iq_bank,pcm_read_en,iq_read_en,payload_bank;
 wire [4:0] payload_word;
 wire [63:0] pcm_word,iq_word;
 pmw_dma_block_collect #(.CHANNELS(CHANNELS),.SAMPLE_W(16),.LOW_AREA(LOW_AREA),
 .IMPLICIT_INDEX(IMPLICIT_PCM_INDEX),.PACKED(PACKED_DMA)) pcm_collect(
 .clk(clk),.rst(rst),.sample_valid(pcm_valid&&pcm_ok),.sample_ready(pcm_collect_ready),
 .sample_channel(pcm_channel),.sample_index(ordinal_now),.sample_data(pcm_data),
 .block_valid(pcm_block_valid),.block_ready(pcm_block_ready),.block_channel(pcm_block_channel),
 .block_start(pcm_block_start),.block_data(pcm_block_data),.packed_bank(pcm_bank),
 .packed_read_en(pcm_read_en),.packed_read_bank(payload_bank),
 .packed_read_word(payload_word),.packed_read_data(pcm_word),.sticky_fault(pcm_fault));
 pmw_dma_block_collect #(.CHANNELS(IQ_CHANNELS),.SAMPLE_W(48),.LOW_AREA(LOW_AREA),
 .SPLIT_INDEX_CHECK(DYNAMIC_ROUTES&&LOW_AREA),.PACKED(PACKED_DMA)) iq_collect(
 .clk(clk),.rst(rst),.sample_valid(digital_valid&&iq_ok),.sample_ready(iq_collect_ready),
 .sample_channel(iq_collect_channel),.sample_index(digital_frame/HOP),.sample_data({digital_q,digital_i}),
 .block_valid(iq_block_valid),.block_ready(iq_block_ready),.block_channel(iq_block_rank),
 .block_start(iq_block_start),.block_data(iq_block_data),.packed_bank(iq_bank),
 .packed_read_en(iq_read_en),.packed_read_bank(payload_bank),
 .packed_read_word(payload_word),.packed_read_data(iq_word),.sticky_fault(iq_fault));
 reg [MW-1:0] metric_head,metric_tail;
 reg [MW:0] metric_used;
 wire [191:0] metric_entry;
 wire metric_pending=metric_used!=0;
 wire metric_ready;
 wire metric_pop=metric_pending&&metric_ready;
 wire metric_arrival=metric_valid||event_start||event_end||gap_detected;
 wire metric_push=metric_arrival&&(metric_used<METRIC_DEPTH||metric_pop);
 wire [191:0] metric_input={metric_valid?noise_power_sum:58'd0,metric_valid?block_power_sum:58'd0,
 metric_frame,metric_channel,metric_valid,gap_detected,event_end,event_start,rx_active};
 generate if(PACKED_DMA) begin: metric_packed
   // Cache only an empty-queue arrival or one-entry replacement. For
   // other pops synchronously read the successor on the very same edge.
   // That gives the original arbitration visibility without relying on
   // device-specific read-during-write behavior.
   (* ram_style="block" *) reg [191:0] fifo_mem[0:METRIC_DEPTH-1];
   reg [191:0] ram_head,bypass_head;
   reg bypass_valid;
   wire [MW-1:0] next_head=metric_head+1'b1;
   wire use_bypass=metric_push&&(!metric_pending||(metric_pop&&metric_used==1));
   assign metric_entry=bypass_valid?bypass_head:ram_head;
   always @(posedge clk) begin
     if(!rst&&metric_push) fifo_mem[metric_tail]<=metric_input;
     if(!rst&&metric_pop&&metric_used>1) ram_head<=fifo_mem[next_head];
     if(!rst&&use_bypass) bypass_head<=metric_input;
     if(rst) bypass_valid<=0;
     else if(metric_pop||!metric_pending) bypass_valid<=use_bypass;
   end
 end else begin: metric_legacy
   reg [191:0] fifo_mem[0:METRIC_DEPTH-1];
   assign metric_entry=fifo_mem[metric_head];
   always @(posedge clk) if(!rst&&metric_push) fifo_mem[metric_tail]<=metric_input;
 end endgenerate
 always @(posedge clk) begin
 if(rst) begin metric_head<=0;metric_tail<=0;metric_used<=0;metric_overflow<=0;end
 else begin
 if(metric_arrival&&!metric_push) metric_overflow<=1;
 if(metric_push) begin
 metric_tail<=metric_tail+1'b1;
 end
 if(metric_pop) metric_head<=metric_head+1'b1;
 case({metric_push,metric_pop})
 2'b10:metric_used<=metric_used+1'b1;
 2'b01:metric_used<=metric_used-1'b1;
 default:metric_used<=metric_used;
 endcase
 end
 end
 pmw_dma_compact_axis #(.PACKED(PACKED_DMA)) serializer_inst(
 .clk(clk),.rst(rst),
 .pcm_valid(pcm_block_valid),.pcm_ready(pcm_block_ready),.pcm_channel(pcm_block_channel),
 .pcm_start(pcm_block_start),.pcm_data(pcm_block_data),
 .iq_valid(iq_block_valid),.iq_ready(iq_block_ready),.iq_channel(DYNAMIC_ROUTES?iq_block_rank:global_route(iq_block_rank)),
 .iq_start(iq_block_start),.iq_data(iq_block_data),
 .pcm_bank(pcm_bank),.iq_bank(iq_bank),.pcm_word(pcm_word),.iq_word(iq_word),
 .pcm_read_en(pcm_read_en),.iq_read_en(iq_read_en),.payload_bank(payload_bank),.payload_word(payload_word),
 .metric_valid(metric_pending),.metric_ready(metric_ready),.metric_channel(metric_entry[11:5]),
 .metric_frame(metric_entry[75:12]),.metric_flags(metric_entry[4:0]),
 .metric_power(metric_entry[133:76]),.metric_noise(metric_entry[191:134]),
 .m_axis_tdata(m_axis_tdata),.m_axis_tkeep(m_axis_tkeep),.m_axis_tvalid(m_axis_tvalid),
 .m_axis_tlast(m_axis_tlast),.m_axis_tready(m_axis_tready));
endmodule
