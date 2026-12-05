module tb_channel_index;
 localparam [511:0] MASK=(512'd1<<0)|(512'd1<<17)|(512'd1<<255)|(512'd1<<511);
 reg [8:0] fft_bin;
 wire selected;
 wire [6:0] channel_id;
 pmw_channel_index #(.MASK(MASK)) dut(.*);
 integer expected_id,test_idx;
 initial begin
 expected_id=0;
 for(test_idx=0;test_idx<512;test_idx=test_idx+1) begin
 fft_bin=test_idx;#1;
 if(selected!==MASK[test_idx]) $fatal(1,"selection");
 if(selected) begin
 if(channel_id!=expected_id) $fatal(1,"dense ID");
 expected_id=expected_id+1;
 end
 end
 if(expected_id!=4) $fatal(1,"count");
 $display("PASS dense channel mapping");$finish;
 end
endmodule
