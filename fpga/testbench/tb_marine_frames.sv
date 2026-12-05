module tb_marine_frames;
 parameter N=256;
 localparam W=$clog2(N),LANES=N/64;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,write_valid=0,ready=1;
 reg [31:0] write_iq;
 wire valid,done,error;
 wire [W-1:0] bin;
 wire signed [23:0] out_i,out_q;
 wire [63:0] output_frame;
 `include "marine_params.vh"
 pmw_channelizer_ref #(.N(N),.LANES(LANES),.SHIFT(PHASE_SHIFT),
 .MASK(MARINE_MASK),.COEFF_FILE("marine.mem"),.TWIDDLE_FILE("marine_twiddle.mem")) dut(.*);
 integer fd,k,rc,i,q,ei,eq,eb,count,cycles,f,ns;
 initial begin
 fd=$fopen("marine_frames.txt","r");if(!fd) $fatal(1,"vectors");
 repeat(2) @(negedge clk);rst=0;
 for(f=0;f<3;f=f+1) begin
 ns=(f==0)?16*N:N/2;
 for(k=0;k<ns;k=k+1) begin
 rc=$fscanf(fd,"%d %d",i,q);if(rc!=2) $fatal(1,"input");
 write_valid=1;write_iq={q[15:0],i[15:0]};@(negedge clk);
 end
 write_valid=0;count=0;cycles=0;
 while(!done) begin
 ready=(cycles%5!=0);#1;
 if(error) $fatal(1,"channelizer error");
 if(valid&&ready) begin
 rc=$fscanf(fd,"%d %d %d",eb,ei,eq);
 if(rc!=3||bin!=eb||out_i!==ei||out_q!==eq||output_frame!=f*(N/2))
 $fatal(1,"marine frame %d bin %d",f,bin);
 count=count+1;
 end
 @(negedge clk);cycles=cycles+1;
 if(cycles>12000) $fatal(1,"timeout");
 end
 if(count!=MARINE_COUNT) $fatal(1,"count");
 @(negedge clk);
 end
 $display("PASS marine frames N=%0d",N);$finish;
 end
endmodule
