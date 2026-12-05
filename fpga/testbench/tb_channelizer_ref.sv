module tb_channelizer_ref;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,write_valid=0,ready=1;
 reg [31:0] write_iq;
 wire valid,done,error;
 wire [7:0] bin;
 wire signed [23:0] out_i,out_q;
 wire [63:0] output_frame;
 pmw_channelizer_ref #(.SHIFT(0),.COEFF_FILE("channelizer.mem")) dut(.*);
 integer fd,k,rc,i,q,ei,eq,count,cycles;
 initial begin
 fd=$fopen("channelizer.txt","r");if(!fd) $fatal(1,"vectors");
 repeat(2) @(negedge clk);rst=0;
 for(k=0;k<4096;k=k+1) begin
 rc=$fscanf(fd,"%d %d",i,q);if(rc!=2) $fatal(1,"input");
 write_valid=1;write_iq={q[15:0],i[15:0]};@(negedge clk);
 end
 write_valid=0;count=0;cycles=0;
 while(!done) begin
 #1;
 if(error) $fatal(1,"channelizer error");
 if(valid) begin
 rc=$fscanf(fd,"%d %d",ei,eq);
 if(rc!=2||bin!=count||out_i!==ei||out_q!==eq||output_frame!=0)
 $fatal(1,"channelizer mismatch bin %d",bin);
 count=count+1;
 end
 @(negedge clk);cycles=cycles+1;
 if(cycles>7000) $fatal(1,"timeout");
 end
 if(count!=256) $fatal(1,"count");
 $display("PASS IQ to FFT channelizer");$finish;
 end
endmodule
