module tb_audio_rate;
 localparam W=3;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,valid=0;
 reg [W-1:0] bin;
 reg [63:0] frame_index;
 wire out_valid,discontinuity;
 wire [W-1:0] out_bin;
 wire [63:0] out_frame;
 wire [2:0] fir_phase;
 pmw_audio_rate #(.W(W)) dut(.*);
 integer sample_no,channel_no,tick_expected,output_count=0;
 integer next_tick[0:7];
 reg expected_valid;
 initial begin
 for(channel_no=0;channel_no<8;channel_no=channel_no+1) next_tick[channel_no]=0;
 repeat(2) @(negedge clk);rst=0;
 for(sample_no=0;sample_no<500;sample_no=sample_no+1)
 for(channel_no=0;channel_no<8;channel_no=channel_no+1) begin
 valid=1;bin=channel_no;frame_index=sample_no*4;
 tick_expected=next_tick[channel_no]-8*sample_no;
 expected_valid=tick_expected<8;
 @(negedge clk);
 if(out_valid!==expected_valid||discontinuity) $fatal(1,"rate admission");
 if(expected_valid) begin
 if(out_bin!=channel_no||out_frame!=sample_no*4||fir_phase!=tick_expected)
 $fatal(1,"polyphase index");
 next_tick[channel_no]=next_tick[channel_no]+25;output_count=output_count+1;
 end
 end
 if(output_count!=1280) $fatal(1,"output count");
 valid=1;bin=0;frame_index=3000;@(negedge clk);
 if(!out_valid||!discontinuity||fir_phase!=0) $fatal(1,"gap reset");
 $display("PASS audio 8/25 scheduler 1280 outputs");$finish;
 end
endmodule
