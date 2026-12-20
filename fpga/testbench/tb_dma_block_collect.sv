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
 initial begin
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
 sample_valid=1;sample_channel=0;sample_index=130;sample_data=0;
 @(negedge clk);sample_valid=0;
 if(!sticky_fault) $fatal(1,"missing continuity fault");
 $display("PASS compact block collector 384 samples, 12 blocks, stalls and discontinuity");
 $finish;
 end
endmodule
