// Sustained worst-case burst of 93 voice channels every 2000 clocks.
module tb_voice_pipeline;
 localparam integer CHANNELS=93,FRAMES=100;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,in_valid=0,pcm_ready=1;
 reg [6:0] channel_id=0;
 reg [63:0] frame_index=0;
 reg signed [23:0] iq_i=0,iq_q=0;
 wire pcm_valid,metric_valid,rx_active,event_start,event_end,gap_detected,overrun;
 wire [6:0] pcm_channel,metric_channel;
 wire [63:0] pcm_frame,metric_frame;
 wire signed [15:0] pcm_data;
 wire [57:0] block_power_sum,noise_power_sum;
 pmw_voice_pipeline #(.BLOCK_SAMPLES(10),.ATTACK_BLOCKS(3),.HANG_BLOCKS(5)) dut(.*);
 integer cycle_idx=0,pcm_count=0,metric_count=0,start_count=0,stop_count=0;
 integer channel_idx,frame_idx,phase_idx;
 integer pcm_ticks[0:CHANNELS-1];
 reg [6:0] expected_channel;
 always @(posedge clk) if(!rst) begin
 cycle_idx=cycle_idx+1;
 if(overrun||gap_detected) $fatal(1,"voice overrun or gap");
 if(pcm_valid&&pcm_ready) begin
 expected_channel=pcm_count%CHANNELS;
 if(pcm_channel!==expected_channel||pcm_frame!==(64'd256*(pcm_ticks[pcm_channel]/8)))
 $fatal(1,"voice PCM order or timestamp %0d",pcm_count);
 pcm_ticks[pcm_channel]=pcm_ticks[pcm_channel]+25;
 pcm_count=pcm_count+1;
 end
 if(metric_valid) begin
 if(metric_channel>=CHANNELS) $fatal(1,"metric channel");
 metric_count=metric_count+1;
 end
 if(event_start) start_count=start_count+1;
 if(event_end) stop_count=stop_count+1;
 end
 initial begin
 for(channel_idx=0;channel_idx<CHANNELS;channel_idx=channel_idx+1) pcm_ticks[channel_idx]=0;
 repeat(2) @(negedge clk);rst=0;
 for(frame_idx=0;frame_idx<FRAMES;frame_idx=frame_idx+1) begin
 frame_index=frame_idx*256;
 for(channel_idx=0;channel_idx<CHANNELS;channel_idx=channel_idx+1) begin
 in_valid=1;channel_id=channel_idx;
 // constant carrier for even channels, below threshold for odd channels
 iq_i=(channel_idx%2==0&&frame_idx<40)?100000:64;
 iq_q=0;
 @(negedge clk);
 end
 in_valid=0;
 for(phase_idx=CHANNELS;phase_idx<2000;phase_idx=phase_idx+1) begin
 pcm_ready=(phase_idx%13!=0);
 @(negedge clk);
 end
 pcm_ready=1;
 end
 repeat(2000) @(negedge clk);
 if(pcm_count!=CHANNELS*32||metric_count!=CHANNELS*10||start_count!=47||stop_count!=47)
 $fatal(1,"voice totals PCM=%0d metrics=%0d start=%0d end=%0d",pcm_count,metric_count,start_count,stop_count);
 $display("PASS voice pipeline 93 channels PCM=%0d metrics=%0d events=%0d/%0d",pcm_count,metric_count,start_count,stop_count);
 $finish;
 end
endmodule
