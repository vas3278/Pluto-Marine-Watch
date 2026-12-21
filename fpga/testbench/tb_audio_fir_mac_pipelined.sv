module tb_audio_fir_mac_pipelined;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,in_valid=0,out_ready=0;
 wire in_ready,out_valid;
 reg [2:0] channel_id;
 reg [63:0] frame_index;
 reg signed [15:0] audio_in;
 wire [2:0] out_channel;
 wire [63:0] out_frame;
 wire signed [15:0] audio_out;
 pmw_audio_fir_mac_pipelined #(.CHANNELS(8),.W(3),.HOP(4),.DEPTH(16)) dut(.*);
 wire burst_done,tag_done;
 tb_audio_fir_tag_wrap tag_check(.clk(clk),.tag_done(tag_done));
 tb_audio_fir_mac_burst burst_check(.clk(clk),.rst(rst),.burst_done(burst_done));
 integer input_fd,expected_fd,record_idx,read_count,channel_idx,frame_no,input_pcm,expected_valid,expected_gap,expected_pcm;
 integer actual_channel,actual_frame,actual_pcm,output_count=0,cycle_count=0;
 reg stalled=0;
 reg [82:0] held_data;
 always @(posedge clk) if(!rst) begin
 cycle_count=cycle_count+1;
 if(stalled&&(!out_valid||{out_channel,out_frame,audio_out}!==held_data)) $fatal(1,"unstable audio output");
 stalled=out_valid&&!out_ready;held_data={out_channel,out_frame,audio_out};
 if(out_valid&&out_ready) begin
 read_count=$fscanf(expected_fd,"%d %d %d",actual_channel,actual_frame,actual_pcm);
 if(read_count!=3||out_channel!=actual_channel||out_frame!=actual_frame||audio_out!==actual_pcm[15:0])
 $fatal(1,"audio MAC mismatch output %0d",output_count);
 output_count=output_count+1;
 end
 if(cycle_count>100000) $fatal(1,"timeout");
 end
 always @(negedge clk) if(!rst) #1 out_ready=(cycle_count%11>3);
 initial begin
 input_fd=$fopen("audio_vectors.txt","r");expected_fd=$fopen("audio_mac_expected.txt","r");
 if(!input_fd||!expected_fd) $fatal(1,"vectors");
 repeat(2) @(negedge clk);#2;rst=0;
 for(record_idx=0;record_idx<4000;record_idx=record_idx+1) begin
 if($fscanf(input_fd,"%d %d %d %d %d %d",channel_idx,frame_no,input_pcm,expected_valid,expected_gap,expected_pcm)!=6) $fatal(1,"input");
 in_valid=1;channel_id=channel_idx;frame_index=frame_no;audio_in=input_pcm;
 #1;
 while(!in_ready) begin @(negedge clk);#2;end
 @(negedge clk);#2;
 end
 in_valid=0;
 while(output_count<1280) begin @(negedge clk);#2;end
 repeat(30) @(negedge clk);
 if(output_count!=1280) $fatal(1,"count");
 if (!tag_done) $fatal(1,"frame tag coverage did not finish");
 if (!burst_done) $fatal(1,"36-route burst did not finish");
 $display("PASS pipelined audio MAC 1280 outputs with backpressure");$finish;
 end
endmodule

module tb_audio_fir_mac_burst(input clk,rst,output reg burst_done=0);
 localparam integer ROUTES=36, BURST_LIMIT=27*ROUTES+2;
 reg in_valid=0;
 reg [5:0] channel_id=0;
 wire in_ready,out_valid;
 wire [5:0] out_channel;
 wire [63:0] out_frame;
 wire signed [15:0] audio_out;
 integer send_idx,received=0,cycles=0;
 pmw_audio_fir_mac_pipelined #(.CHANNELS(ROUTES),.W(6),.HOP(256)) dut(
 .clk(clk),.rst(rst),.in_valid(in_valid),.in_ready(in_ready),
 .channel_id(channel_id),.frame_index(64'd0),.audio_in(16'sd0),
 .out_valid(out_valid),.out_ready(1'b1),.out_channel(out_channel),
 .out_frame(out_frame),.audio_out(audio_out));
 always @(posedge clk) if(!rst&&!burst_done&&(in_valid||cycles>0)) begin
   cycles=cycles+1;
   if(in_valid&&!in_ready) $fatal(1,"36-route burst rejected input");
   if(out_valid) begin
     if(out_channel!==received[5:0] || out_frame!==64'd0 || audio_out!==16'sd0)
       $fatal(1,"36-route burst output data/order");
     received=received+1;
   end
   if(cycles>BURST_LIMIT) $fatal(1,"36-route burst exceeds %0d cycles",BURST_LIMIT);
   if(received==ROUTES) begin
     burst_done<=1;
     $display("PASS 36-route pipelined audio burst in %0d cycles",cycles);
   end
 end
 initial begin
   wait(!rst);
   for(send_idx=0;send_idx<ROUTES;send_idx=send_idx+1) begin
     @(negedge clk); in_valid=1; channel_id=send_idx[5:0];
   end
   @(negedge clk); in_valid=0;
 end
endmodule

module tb_audio_fir_tag_wrap(input clk,output reg tag_done=0);
 reg rst=1,in_valid=0,out_ready=0;
 wire in_ready,out_valid;
 reg [63:0] frame_index;
 wire [63:0] out_frame;
 wire out_channel;
 wire signed [15:0] audio_out;
 pmw_audio_fir_mac_pipelined #(.CHANNELS(2),.W(1),.HOP(256),.DEPTH(16)) dut(
 .clk(clk),.rst(rst),.in_valid(in_valid),.in_ready(in_ready),.channel_id(1'b0),
 .frame_index(frame_index),.audio_in(16'sd0),.out_ready(out_ready),
 .out_valid(out_valid),.out_channel(out_channel),.out_frame(out_frame),.audio_out(audio_out));
 task automatic send_tag(input [63:0] test_frame,input bit want_contiguous);
 begin
   @(negedge clk); frame_index=test_frame;in_valid=1;#1;
   if(dut.contiguous!==want_contiguous) $fatal(1,"frame tag %h",test_frame);
   while(!in_ready) @(negedge clk);
   @(negedge clk);in_valid=0;
 end
 endtask
 initial begin
 repeat(2) @(negedge clk);rst=0;
 send_tag(64'hffffffffffffff09,0);
 repeat(30) @(negedge clk);
 if(!out_valid||out_frame!==64'hffffffffffffff09||audio_out!==16'sd0)
   $fatal(1,"frame tag output held under backpressure");
 out_ready=1;
 send_tag(64'h0000000000000009,1);
 send_tag(64'h0000000000000109,1);
 send_tag(64'h0000000000000309,0);
 send_tag(64'h000000000000040a,0);
 send_tag(64'h000000000000050a,1);
 @(negedge clk);rst=1;@(negedge clk);rst=0;
 send_tag(64'h000000000000060a,0);
 send_tag(64'h000000000000070a,1);
 tag_done=1;
 end
endmodule
