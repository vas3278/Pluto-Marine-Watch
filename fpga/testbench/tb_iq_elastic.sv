module tb_iq_elastic;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,in_valid=0,out_ready=0;
 wire in_ready,out_valid;
 reg [118:0] in_data=0;
 wire [118:0] out_data;
 pmw_iq_elastic dut(.*);
 integer wr=0,rd=0,k;
 reg [118:0] expected[0:1023];
 always @(posedge clk) begin
   if(rst) begin wr=0;rd=0;end
   else begin
     if(in_ready!==(wr-rd<2)||out_valid!==(wr!=rd)) $fatal(1,"occupancy/ready");
     if(out_valid&&out_data!==expected[rd]) $fatal(1,"order or stalled data");
     if(out_valid&&out_ready) rd=rd+1;
     if(in_valid&&in_ready) begin expected[wr]=in_data;wr=wr+1;end
   end
 end
 initial begin
   repeat(3) @(negedge clk);rst=0;
   for(k=0;k<600;k=k+1) begin
     in_valid=k%9!=8;
     out_ready=k%47>20;
     if(in_ready||!in_valid) in_data={k[22:0],k[31:0],~k[31:0],k[31:0]};
     @(negedge clk);
   end
   // Reset drops queued data, never validating stale payload.
   rst=1;in_valid=0;repeat(2) @(negedge clk);rst=0;
   in_valid=1;out_ready=1;in_data='1;
   @(negedge clk);in_valid=0;
   repeat(5) @(negedge clk);
   if(rd!=1||wr!=1||out_valid) $fatal(1,"epoch flush/drain");
   $display("PASS IQ elastic order, stalls, full/drain and reset");$finish;
 end
endmodule
