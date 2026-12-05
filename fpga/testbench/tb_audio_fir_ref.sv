module tb_audio_fir_ref;
 localparam W=3;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,valid=0;
 reg [W-1:0] bin;
 reg [63:0] frame_index;
 reg signed [15:0] audio_in;
 wire out_valid,gap_detected;
 wire [W-1:0] out_bin;
 wire [63:0] out_frame;
 wire signed [15:0] audio_out;
 pmw_audio_fir_ref #(.W(W)) dut(.*);
 integer input_fd,expected_fd,record_idx,read_count,channel_idx,frame_no,input_pcm,expected_valid,expected_gap,expected_pcm,output_count;
 initial begin
 input_fd=$fopen("audio_vectors.txt","r");
 if(!input_fd) $fatal(1,"missing audio vectors");
 repeat(2) @(negedge clk);rst=0;output_count=0;
 for(record_idx=0;record_idx<4000;record_idx=record_idx+1) begin
 read_count=$fscanf(input_fd,"%d %d %d %d %d %d",channel_idx,frame_no,input_pcm,expected_valid,expected_gap,expected_pcm);
 if(read_count!=6) $fatal(1,"vector read");
 valid=1;bin=channel_idx;frame_index=frame_no;audio_in=input_pcm;
 @(negedge clk);
 if(out_valid!==expected_valid[0]||gap_detected!==expected_gap[0]) $fatal(1,"audio control mismatch");
 if(out_valid) begin
 if(out_bin!=channel_idx||out_frame!=frame_no||audio_out!==expected_pcm[15:0])
 $fatal(1,"audio sample mismatch record %0d got %d expected %d",record_idx,audio_out,expected_pcm);
 output_count=output_count+1;
 end
 end
 $display("PASS audio FIR %0d outputs",output_count);$finish;
 end
endmodule
