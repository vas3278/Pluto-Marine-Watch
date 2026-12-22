// Two 32-sample slots per dense channel. Output remains stable under stalls.
// Explicit input indices are absolute sample ordinals (not raw ADC ticks).
// IMPLICIT_INDEX is for the low-area PCM stream with no external ordinal.
module pmw_dma_block_collect #(
 parameter integer CHANNELS=90,SAMPLE_W=16,IDW=7,LOW_AREA=0,IMPLICIT_INDEX=0,SPLIT_INDEX_CHECK=0,PACKED=0
)(
 input wire clk,rst,sample_valid,
 output wire sample_ready,
 input wire [IDW-1:0] sample_channel,
 input wire [63:0] sample_index,
 input wire [SAMPLE_W-1:0] sample_data,
 output reg block_valid,
 input wire block_ready,
 output reg [IDW-1:0] block_channel,
 output reg [63:0] block_start,
 output reg [32*SAMPLE_W-1:0] block_data,
 output wire packed_bank,
 input wire packed_read_en,packed_read_bank,
 input wire [4:0] packed_read_word,
 output wire [63:0] packed_read_data,
 output reg sticky_fault
);
 // Narrow synchronous simple dual-port RAM: one sample write and one read per clock.
 (* ram_style = "block" *) reg [SAMPLE_W-1:0] memory_store[0:64*CHANNELS-1];
 reg [SAMPLE_W-1:0] read_sample;
 reg reading,read_pending;
 reg [5:0] issue_count;
 reg [4:0] capture_count;
 reg [IDW:0] active_slot;
 reg [IDW-1:0] active_channel;
 reg [63:0] start_store[0:2*CHANNELS-1];
 reg [63:0] next_index[0:CHANNELS-1];
 // For implicit PCM only: fill_count already holds the ordinal's low
 // five bits. Count just the completed blocks, once per 32 accepted beats.
 reg [58:0] completed_blocks[0:CHANNELS-1];
 reg [4:0] fill_count[0:CHANNELS-1];
 reg [CHANNELS-1:0] fill_slot,read_slot,seen;
 reg [2*CHANNELS-1:0] ready_slots;
 integer scan_idx,reset_idx;
 reg ready_pick;
 reg [IDW-1:0] pick_channel;
 wire [58:0] completed_at_pick=IMPLICIT_INDEX?completed_blocks[pick_channel]:next_index[pick_channel][63:5];
 // Limit the increment's carry chain without changing the wrap at 2^59.
 function automatic [58:0] advance_completed(input [58:0] completed);
   begin
     advance_completed[19:0]=completed[19:0]+20'd1;
     advance_completed[39:20]=completed[39:20]+{19'd0,(&completed[19:0])};
     advance_completed[58:40]=completed[58:40]+{18'd0,(&completed[39:0])};
   end
 endfunction
 // With contiguous input starting at zero, floor(next_index/32) counts
 // completed blocks. Subtract the one or two still waiting for assembly.
 wire both_ready=ready_slots[2*pick_channel]&&ready_slots[2*pick_channel+1];
 // Subtract modulo 2^59, with no carry chain crossing chunk boundaries.
 function automatic [58:0] adjust_start(input [58:0] completed,input two_ready);
   reg [19:0] amount;
   reg borrow_mid,borrow_hi;
   begin
     amount=two_ready?20'd2:20'd1;
     borrow_mid=completed[19:0]<amount;
     borrow_hi=borrow_mid&&completed[39:20]==20'd0;
     adjust_start[19:0]=completed[19:0]-amount;
     adjust_start[39:20]=completed[39:20]-{19'd0,borrow_mid};
     adjust_start[58:40]=completed[58:40]-{18'd0,borrow_hi};
   end
 endfunction
 reg [IDW-1:0] scan_start;
 integer scan_channel;
 wire channel_ok=sample_channel<CHANNELS;
 wire [IDW:0] write_idx=2*sample_channel+fill_slot[sample_channel];
 assign sample_ready=channel_ok&&!ready_slots[write_idx];
 wire [IDW:0] read_idx=2*pick_channel+read_slot[pick_channel];
 generate if(LOW_AREA) begin: fixed_priority
 // A channel's two slots are statically indexed. Split the search at
 // scan_start to keep the same round-robin order without a rotating mux.
 wire [CHANNELS-1:0] eligible, upper;
 genvar ch;
 for(ch=0;ch<CHANNELS;ch=ch+1) begin: flags
   assign eligible[ch]=read_slot[ch]?ready_slots[2*ch+1]:ready_slots[2*ch];
   assign upper[ch]=eligible[ch]&&(scan_start<=ch);
 end
 integer k;
 reg [IDW-1:0] first,first_upper;
 always @* begin
   first=0;first_upper=0;
   for(k=CHANNELS-1;k>=0;k=k-1) begin
     if(eligible[k]) first=k;
     if(upper[k]) first_upper=k;
   end
   ready_pick=|eligible;
   pick_channel=(|upper)?first_upper:first;
 end
 end else begin: rotating_priority
 always @* begin
 ready_pick=0;pick_channel=0;scan_channel=0;
 for(scan_idx=0;scan_idx<CHANNELS;scan_idx=scan_idx+1) begin
 scan_channel=scan_start+scan_idx;
 if(scan_channel>=CHANNELS) scan_channel=scan_channel-CHANNELS;
 if(!ready_pick&&ready_slots[2*scan_channel+read_slot[scan_channel]]) begin
 ready_pick=1;pick_channel=scan_channel;
 end
 end
 end
 end endgenerate
 // Keep memory accesses outside reset logic to allow BRAM inference.
 wire index_ok;
 generate if(SPLIT_INDEX_CHECK&&!IMPLICIT_INDEX) begin: parallel_index_check
   wire [63:0] expected=next_index[sample_channel];
   // Keep the byte matches as separate LUT cones. A monolithic equality
   // had mapped to a long CARRY4 chain feeding the RAM write enables.
   (* keep = "true" *) wire [7:0] byte_match;
   genvar byte_no;
   for(byte_no=0;byte_no<8;byte_no=byte_no+1) begin: match_bytes
     assign byte_match[byte_no]=!(|(sample_index[byte_no*8+:8]^expected[byte_no*8+:8]));
   end
   // First samples must still start at zero. Select the comparison result,
   // not 64 bits of expected ordinal, on the per-channel seen flag.
   assign index_ok=seen[sample_channel] ? (&byte_match) : (sample_index==64'd0);
 end else begin: original_index_check
   assign index_ok=IMPLICIT_INDEX||(sample_index==(seen[sample_channel]?next_index[sample_channel]:64'd0));
 end endgenerate
 wire write_sample= !rst && sample_valid && sample_ready && index_ok;
 // The serializer may hold one published bank while this collector assembles
 // the next. Publication/free of the source sample slot is unchanged.
 generate if(PACKED) begin: stage
   reg write_bank;
   assign packed_bank=!write_bank;
   reg [63:0] q;
   assign packed_read_data=q;
   reg [47:0] residue;
   reg [4:0] word_idx;
   wire [1:0] quarter=capture_count[1:0];
   wire pack_write=reading&&read_pending&&(SAMPLE_W==48 ? quarter!=0 : quarter==3);
   wire [47:0] full_sample=48'(read_sample);
   wire [63:0] iq_word=quarter==1 ? {full_sample[15:0],residue}
       : quarter==2 ? {full_sample[31:0],residue[31:0]}
       : {full_sample,residue[15:0]};
   wire [63:0] write_word=SAMPLE_W==48 ? iq_word : {read_sample[15:0],residue};
   localparam integer ADDR_W=SAMPLE_W==48 ? 5 : 3;
   (* ram_style="block" *) reg [63:0] words [0:(2<<ADDR_W)-1];
   always @(posedge clk) begin
     if(!rst&&pack_write) words[{write_bank,word_idx[ADDR_W-1:0]}]<=write_word;
     if(!rst&&packed_read_en) q<=words[{packed_read_bank,packed_read_word[ADDR_W-1:0]}];
   end
   always @(posedge clk) begin
     if(rst) begin write_bank<=0;word_idx<=0;end
     else if(reading&&read_pending) begin
       if(SAMPLE_W==48) case(quarter)
         0: residue<=full_sample;
         1: residue[31:0]<=full_sample[47:16];
         2: residue[15:0]<=full_sample[47:32];
         default: ;
       endcase
       else residue<={read_sample[15:0],residue[47:16]};
       if(capture_count==31) begin write_bank<=!write_bank;word_idx<=0;end
       else if(pack_write) word_idx<=word_idx+1'b1;
     end
   end
 end else begin: direct_payload
   assign packed_bank=0;
   assign packed_read_data=0;
 end endgenerate
 always @(posedge clk) begin
 if(write_sample) memory_store[{write_idx,fill_count[sample_channel]}]<=sample_data;
 if(!rst && reading && issue_count<32)
 read_sample<=memory_store[{active_slot,issue_count[4:0]}];
 end
 always @(posedge clk) begin
 if(rst) begin
 fill_slot<=0;read_slot<=0;seen<=0;ready_slots<=0;
 if(PACKED) block_data<=0;
 block_valid<=0;sticky_fault<=0;scan_start<=0;
 reading<=0;read_pending<=0;issue_count<=0;capture_count<=0;active_slot<=0;active_channel<=0;
 for(reset_idx=0;reset_idx<CHANNELS;reset_idx=reset_idx+1) fill_count[reset_idx]<=0;
 end else begin
 if(sample_valid&&!channel_ok) sticky_fault<=1;
 if(sample_valid&&sample_ready) begin
 if(!index_ok) sticky_fault<=1;
 else begin
 if(!IMPLICIT_INDEX) begin
   seen[sample_channel]<=1;next_index[sample_channel]<=sample_index+1'b1;
 end
 if(!LOW_AREA&&fill_count[sample_channel]==0) start_store[write_idx]<=sample_index;
 fill_count[sample_channel]<=fill_count[sample_channel]+1'b1;
 if(fill_count[sample_channel]==31) begin
 if(IMPLICIT_INDEX) begin
   completed_blocks[sample_channel]<=seen[sample_channel]?
     advance_completed(completed_blocks[sample_channel]):59'd1;
   seen[sample_channel]<=1;
 end
 ready_slots[write_idx]<=1;
 fill_slot[sample_channel]<=!fill_slot[sample_channel];
 end
 end
 end
 if(block_valid&&block_ready) block_valid<=0;
 if(!reading&&(!block_valid||block_ready)&&ready_pick) begin
 reading<=1;active_slot<=read_idx;active_channel<=pick_channel;
 block_channel<=pick_channel;
 // Both operands belong to the same selection edge. Additional writes
 // can advance next_index or change slot occupancy during assembly.
 // While !block_valid, block_start doubles as the private snapshot.
 block_start<=LOW_AREA?{completed_at_pick,4'b0,both_ready}:start_store[read_idx];
 issue_count<=0;capture_count<=0;read_pending<=0;
 end else if(reading) begin
 if(LOW_AREA&&issue_count==0) block_start<={adjust_start(block_start[63:5],block_start[0]),5'b0};
 read_pending<=issue_count<32;
 if(issue_count<32) issue_count<=issue_count+1'b1;
 if(read_pending) begin
 if(PACKED) begin end
 else if(LOW_AREA) block_data<={read_sample,block_data[32*SAMPLE_W-1:SAMPLE_W]};
 else block_data[capture_count*SAMPLE_W+:SAMPLE_W]<=read_sample;
 capture_count<=capture_count+1'b1;
 if(capture_count==31) begin
 reading<=0;read_pending<=0;block_valid<=1;
 ready_slots[active_slot]<=0;read_slot[active_channel]<=!read_slot[active_channel];
 scan_start<=active_channel==CHANNELS-1?0:active_channel+1'b1;
 end
 end
 end
 end
 end
endmodule
