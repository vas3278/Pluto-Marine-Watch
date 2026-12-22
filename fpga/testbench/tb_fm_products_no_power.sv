module tb_fm_products_no_power;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,valid=0;
 reg [6:0] bin;
 reg [63:0] frame_index;
 reg signed [23:0] iq_i,iq_q;
 wire old_valid,new_valid,old_good,new_good;
 wire [6:0] old_bin,new_bin;
 wire [63:0] old_frame,new_frame;
 wire signed [48:0] old_dot,new_dot,old_cross,new_cross;
 wire [48:0] old_power,new_power;
 pmw_fm_products #(.W(7),.N(30),.HOP(256)) old_inst(
 .clk(clk),.rst(rst),.valid(valid),.bin(bin),.frame_index(frame_index),.iq_i(iq_i),.iq_q(iq_q),
 .out_valid(old_valid),.phase_valid(old_good),.out_bin(old_bin),.out_frame(old_frame),
 .dot(old_dot),.cross_product(old_cross),.power(old_power));
 pmw_fm_products #(.W(7),.N(30),.HOP(256),.POWER_OUTPUT(0)) new_inst(
 .clk(clk),.rst(rst),.valid(valid),.bin(bin),.frame_index(frame_index),.iq_i(iq_i),.iq_q(iq_q),
 .out_valid(new_valid),.phase_valid(new_good),.out_bin(new_bin),.out_frame(new_frame),
 .dot(new_dot),.cross_product(new_cross),.power(new_power));
 integer count=0,idx,seed=32'h5fda4321;
 always @(posedge clk) begin
   #1;
   if(old_valid!==new_valid) $fatal(1,"valid mismatch");
   if(old_valid) begin
     if({old_good,old_bin,old_frame,old_dot,old_cross}!==
        {new_good,new_bin,new_frame,new_dot,new_cross} || new_power!==49'd0)
        $fatal(1,"FM product differs");
     count=count+1;
   end
 end
 initial begin
   repeat(2) @(negedge clk);rst=0;
   for(idx=0;idx<6000;idx=idx+1) begin
     valid=1;bin=idx%30;frame_index=(idx/30)*256;
     iq_i=$random(seed);iq_q=$random(seed);
     if(idx%17==0) begin iq_i=24'sh800000;iq_q=24'sh7fffff;end
     @(negedge clk);
     if(idx%7==0) begin valid=0;@(negedge clk);end
   end
   valid=0;repeat(5) @(negedge clk);
   if(count!=6000) $fatal(1,"lost samples %0d",count);
   $display("PASS FM without redundant power: %0d exact dot/cross samples",count);
   $finish;
 end
endmodule
