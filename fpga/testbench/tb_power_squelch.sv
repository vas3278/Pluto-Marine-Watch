module tb_power_squelch;
 localparam W=2;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,valid=0;
 reg [W-1:0] bin;
 reg [63:0] frame_index;
 reg [48:0] sample_power;
 wire metric_valid,active,event_start,event_end,gap_detected;
 wire [W-1:0] metric_bin;
 wire [63:0] metric_frame;
 wire [57:0] block_power_sum,noise_power_sum;
 pmw_power_squelch #(.W(W),.BLOCK_SAMPLES(4),.ATTACK_BLOCKS(3),.HANG_BLOCKS(5),.INITIAL_NOISE(100)) dut(.*);
 integer block_idx,sample_idx,channel_idx,starts,ends,metrics;
 reg expected_active;
 initial begin
 starts=0;ends=0;metrics=0;
 repeat(2) @(negedge clk);rst=0;
 for(block_idx=0;block_idx<24;block_idx=block_idx+1)
 for(sample_idx=0;sample_idx<4;sample_idx=sample_idx+1)
 for(channel_idx=0;channel_idx<2;channel_idx=channel_idx+1) begin
 valid=1;bin=channel_idx;frame_index=(block_idx*4+sample_idx)*2;
 sample_power=channel_idx==0&&((block_idx>=3&&block_idx<8)||(block_idx>=10&&block_idx<13)||(block_idx>=19))?1000:100;
 @(negedge clk);
 if(metric_valid!==(sample_idx==3)||gap_detected) $fatal(1,"metric cadence");
 if(metric_valid) begin
 metrics=metrics+1;
 expected_active=channel_idx==0&&((block_idx>=5&&block_idx<17)||block_idx>=21);
 if(active!==expected_active||metric_bin!=channel_idx||metric_frame!=frame_index||
 block_power_sum!=sample_power*4||noise_power_sum!=400) $fatal(1,"squelch state block %0d channel %0d",block_idx,channel_idx);
 end
 if(event_start) begin
 if(channel_idx!=0||sample_idx!=3||(block_idx!=5&&block_idx!=21)) $fatal(1,"unexpected start");
 starts=starts+1;
 end
 if(event_end) begin
 if(channel_idx!=0||sample_idx!=3||block_idx!=17) $fatal(1,"unexpected end");
 ends=ends+1;
 end
 end
 if(starts!=2||ends!=1||metrics!=48) $fatal(1,"event totals");
 valid=1;bin=0;frame_index=1000;sample_power=100;@(negedge clk);
 if(!gap_detected||!event_end||active) $fatal(1,"gap must close active event");
 $display("PASS adaptive squelch two channels attack hang gap");$finish;
 end
endmodule
