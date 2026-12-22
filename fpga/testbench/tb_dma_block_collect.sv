module tb_dma_block_collect;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,sample_valid=0,block_ready=0;
 reg [1:0] sample_channel=0;
 reg [63:0] sample_index=0;
 reg [15:0] sample_data=0;
 wire sample_ready,block_valid,sticky_fault;
 wire [1:0] block_channel;
 wire [63:0] block_start;
 wire [511:0] block_data;
 wire packed_bank; reg packed_read_en=0,packed_read_bank=0; reg [4:0] packed_read_word=0; wire [63:0] packed_read_data;
 pmw_dma_block_collect #(.CHANNELS(3),.IDW(2)) dut(.*);
 wire alt_ready,alt_valid,alt_fault;
 wire [1:0] alt_channel;
 wire [63:0] alt_start;
 wire [511:0] alt_data;
 pmw_dma_block_collect #(.CHANNELS(3),.IDW(2),.LOW_AREA(1)) alt(
 .sample_ready(alt_ready),.block_valid(alt_valid),.sticky_fault(alt_fault),
 .block_channel(alt_channel),.block_start(alt_start),.block_data(alt_data),.*);
 always @(posedge clk) if(!rst) begin
 if({alt_ready,alt_valid,alt_fault}!=={sample_ready,block_valid,sticky_fault})
   $fatal(1,"low-area collector handshake mismatch");
 if(block_valid&&{alt_channel,alt_start,alt_data}!=={block_channel,block_start,block_data})
   $fatal(1,"low-area collector data mismatch");
 end
 wire implicit_ready,implicit_valid,implicit_fault;
 wire [1:0] implicit_channel;
 wire [63:0] implicit_start;
 wire [511:0] implicit_data;
 reg compare_implicit=1;
 // Drive a deliberately nonsensical external index: implicit PCM never
 // uses it. Its handshakes and output must match the explicit reference.
 pmw_dma_block_collect #(.CHANNELS(3),.IDW(2),.LOW_AREA(1),.IMPLICIT_INDEX(1)) implicit_pcm(
 .sample_index(~sample_index),.sample_ready(implicit_ready),.block_valid(implicit_valid),
 .sticky_fault(implicit_fault),.block_channel(implicit_channel),.block_start(implicit_start),
 .block_data(implicit_data),.*);
 always @(posedge clk) if(!rst&&compare_implicit) begin
   if({implicit_ready,implicit_valid,implicit_fault}!=={sample_ready,block_valid,sticky_fault})
     $fatal(1,"implicit PCM handshake mismatch");
   if(block_valid&&{implicit_channel,implicit_start,implicit_data}!=={block_channel,block_start,block_data})
     $fatal(1,"implicit PCM data or timestamp mismatch");
 end
 wire split_ready,split_valid,split_fault;
 wire [1:0] split_channel;
 wire [63:0] split_start;
 wire [511:0] split_data;
 pmw_dma_block_collect #(.CHANNELS(3),.IDW(2),.LOW_AREA(1),.SPLIT_INDEX_CHECK(1)) split_index(
 .sample_ready(split_ready),.block_valid(split_valid),.sticky_fault(split_fault),
 .block_channel(split_channel),.block_start(split_start),.block_data(split_data),.*);
 always @(posedge clk) if(!rst) begin
   if({split_ready,split_valid,split_fault}!=={alt_ready,alt_valid,alt_fault})
     $fatal(1,"split IQ check changed the handshake or fault");
   if(split_valid&&{split_channel,split_start,split_data}!=={alt_channel,alt_start,alt_data})
     $fatal(1,"split IQ check changed data or the block timestamp");
 end
 integer sent_count=0,finished_count=0,cycle_idx=0,sample_idx;
 integer received_count[0:2];
 reg stalled=0,accepted=0;
 reg [511:0] held_data;
 reg [1:0] held_channel;
 reg [63:0] held_start;
 always @(posedge clk) if(!rst) begin
 accepted=sample_valid&&sample_ready;
 if(stalled&&(!block_valid||block_data!==held_data||block_channel!==held_channel||block_start!==held_start))
 $fatal(1,"block changed under stall");
 stalled=block_valid&&!block_ready;
 held_data=block_data;held_channel=block_channel;held_start=block_start;
 if(block_valid&&block_ready) begin
 if(block_channel>=3||block_start!=received_count[block_channel]*32) $fatal(1,"channel order");
 for(sample_idx=0;sample_idx<32;sample_idx=sample_idx+1)
 if(block_data[sample_idx*16+:16]!==16'(block_channel*1000+block_start+sample_idx)) $fatal(1,"sample mismatch");
 received_count[block_channel]=received_count[block_channel]+1;
 finished_count=finished_count+1;
 end
 end
 task check_advance(input [58:0] n);
 reg [58:0] expected;
 begin
   expected=n+59'd1;
   if(implicit_pcm.advance_completed(n)!==expected) $fatal(1,"implicit PCM counter carry n=%h",n);
 end
 endtask
 function automatic split_fail_safe(input [4:0] count);
   split_fail_safe=split_fault===1'b1&&split_index.seen[1]===1'b1&&
     split_index.fill_count[1]===count&&split_index.next_index[1]===64'(count);
 endfunction
 integer boundary,second_slot,flipped_bit;
 reg [58:0] base,ordinal;
 task check_adjust(input [58:0] n,input mode);
 reg [58:0] expected;
 begin
   expected=n-(mode?59'd2:59'd1);
   if(alt.adjust_start(n,mode)!==expected) $fatal(1,"timestamp carry mismatch n=%h two=%b",n,mode);
 end
 endtask
 initial begin
 for(boundary=0;boundary<59;boundary=boundary+1) begin
   base=59'd1<<boundary;
   check_advance(base-59'd1);check_advance(base);check_advance(base+59'd1);
   for(second_slot=0;second_slot<2;second_slot=second_slot+1) begin
     check_adjust(base-59'd1,second_slot[0]);check_adjust(base,second_slot[0]);
     check_adjust(base+59'd1,second_slot[0]);check_adjust(base+59'd2,second_slot[0]);
   end
 end
 check_advance(59'd0);check_advance({59{1'b1}});
 check_adjust(59'd0,1'b0);check_adjust(59'd0,1'b1);
 check_adjust({59{1'b1}},1'b0);check_adjust({59{1'b1}},1'b1);
 received_count[0]=0;received_count[1]=0;received_count[2]=0;
 repeat(3) @(negedge clk);rst=0;
 while(finished_count<12&&cycle_idx<4000) begin
 sample_valid=sent_count<384;
 sample_channel=sent_count%3;
 sample_index=sent_count/3;
 sample_data=sample_channel*1000+sample_index;
 block_ready=(cycle_idx>220)&&(cycle_idx%7!=0)&&(cycle_idx%113<80);
 @(negedge clk);
 if(accepted) sent_count=sent_count+1;
 cycle_idx=cycle_idx+1;
 end
 if(sent_count!=384||finished_count!=12||sticky_fault) $fatal(1,"collector totals");
 compare_implicit=0;
 sample_valid=1;sample_channel=0;sample_index=130;sample_data=0;
 @(negedge clk);sample_valid=0;
 if(!sticky_fault) $fatal(1,"missing continuity fault");
 if(implicit_fault) $fatal(1,"implicit PCM incorrectly checked external ordinal");
 // Reset with one old PCM sample buffered. New blocks must start at zero.
 rst=1;repeat(2) @(negedge clk);rst=0;
 sent_count=0;finished_count=0;cycle_idx=0;stalled=0;
 received_count[0]=0;received_count[1]=0;received_count[2]=0;
 compare_implicit=1;
 while(finished_count<3&&cycle_idx<2000) begin
   sample_valid=sent_count<96;
   sample_channel=sent_count%3;
   sample_index=sent_count/3;
   sample_data=sample_channel*1000+sample_index;
   block_ready=(cycle_idx>130)&&(cycle_idx%3!=0);
   @(negedge clk);
   if(accepted) sent_count=sent_count+1;
   cycle_idx=cycle_idx+1;
 end
 if(sent_count!=96||finished_count!=3||sticky_fault||implicit_fault) $fatal(1,"collector reset totals");
 $display("PASS block collectors: 480 samples, 15 blocks, stalls, reset, carry and explicit discontinuity");
 // Reject single-bit corruption at every position both before and after
 // the channel is seen. Bad beats must not advance the count or write RAM.
 compare_implicit=0;rst=1;sample_valid=0;repeat(2) @(negedge clk);rst=0;
 sample_valid=1;sample_channel=1;
 for(flipped_bit=0;flipped_bit<64;flipped_bit=flipped_bit+1) begin
   sample_index=64'd1<<flipped_bit;
   @(negedge clk);
   if(!split_fault||split_index.seen[1]||split_index.fill_count[1]!==0)
     $fatal(1,"bad first IQ ordinal accepted bit=%0d",flipped_bit);
 end
 sample_index=0;@(negedge clk);
 if(!split_fail_safe(1)) $fatal(1,"valid first beat after invalid IQ was lost");
 for(flipped_bit=0;flipped_bit<64;flipped_bit=flipped_bit+1) begin
   sample_index=64'd1^(64'd1<<flipped_bit);
   @(negedge clk);
   if(!split_fail_safe(1)) $fatal(1,"bad continuation IQ ordinal accepted bit=%0d",flipped_bit);
 end
 sample_index=1;@(negedge clk);sample_valid=0;
 if(!split_fail_safe(2)) $fatal(1,"valid continuation after invalid IQ was lost");
 $display("PASS split IQ check rejects all 128 single-bit corruptions; valid samples resume, fault stays sticky");
 $finish;
 end
endmodule
