module tb_pfb_backend;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,load=0,start=0,ready=0;
 reg [7:0] phase_address;
 reg signed [47:0] sum_i,sum_q;
 reg [63:0] frame_start_index=128;
 wire busy,valid,done,error;
 wire [7:0] bin;
 wire signed [23:0] out_i,out_q;
 localparam [255:0] MASK=(256'd1<<0)|(256'd1<<7)|(256'd1<<255);
 pmw_pfb_backend #(.SHIFT(0),.MASK(MASK)) dut(.route_count(8'd0),.route_lookup_id(),.route_lookup_bin(8'd0),.route_lookup_valid(1'b0),.route_lookup_digital(1'b0),.output_route_id(),.output_route_digital(),.*);
 integer k,fd,rc,ri,rq,ei[0:255],eq[0:255],cycles,count;
 initial begin
 fd=$fopen("fft_frame.txt","r");if(!fd) $fatal(1,"vectors");
 repeat(2) @(negedge clk);rst=0;
 for(k=0;k<256;k=k+1) begin
 rc=$fscanf(fd,"%d %d",ri,rq);if(rc!=2) $fatal(1,"input");
 load=1;phase_address=k;sum_i=ri;sum_q=rq;@(negedge clk);
 end
 load=0;
 for(k=0;k<256;k=k+1) begin
 rc=$fscanf(fd,"%d %d",ri,rq);if(rc!=2) $fatal(1,"output");
 ei[k]=(k%2)?-ri:ri;eq[k]=(k%2)?-rq:rq;
 end
 start=1;@(negedge clk);start=0;cycles=0;count=0;
 while(!done) begin
 ready=(cycles%3==0);#1;
 if(valid&&ready) begin
 if(!MASK[bin]||out_i!==ei[bin]||out_q!==eq[bin]) $fatal(1,"selected output");
 count=count+1;
 end
 @(negedge clk);cycles=cycles+1;
 if(cycles>5000) $fatal(1,"timeout");
 end
 if(count!=3||error) $fatal(1,"count or protocol error");
 $display("PASS PFB backend");$finish;
 end
endmodule
