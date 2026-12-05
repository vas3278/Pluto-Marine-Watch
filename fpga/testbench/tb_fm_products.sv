module tb_fm_products;
 localparam W=3;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,valid=0;
 reg [W-1:0] bin;
 reg [63:0] frame_index;
 reg signed [23:0] iq_i,iq_q;
 wire out_valid,phase_valid;
 wire [W-1:0] out_bin;
 wire [63:0] out_frame;
 wire signed [48:0] dot,cross_product;
 wire [48:0] power;
 pmw_fm_products #(.W(W)) dut(.*);
 integer fd,rc,b,f,i,q,g,received=0;
 reg signed [63:0] d,c,p;
 always @(negedge clk) if(!rst&&out_valid) begin
 rc=$fscanf(fd,"%d %d %d %d %d %d",b,f,g,d,c,p);
 if(rc!=6||out_bin!=b||out_frame!=f||phase_valid!=g||dot!==d[48:0]||cross_product!==c[48:0]||power!==p[48:0])
 $fatal(1,"FM product mismatch record %0d",received);
 received=received+1;
 end
 integer fi,k,ri,rq,rb,rf,rr;
 initial begin
 fi=$fopen("fm_input.txt","r");fd=$fopen("fm_expected.txt","r");
 if(!fi||!fd) $fatal(1,"vectors");
 repeat(2) @(negedge clk);#1;rst=0;
 for(k=0;k<256;k=k+1) begin
 rr=$fscanf(fi,"%d %d %d %d",rb,rf,ri,rq);
 if(rr!=4) $fatal(1,"input");
 valid=1;bin=rb;frame_index=rf;iq_i=ri;iq_q=rq;
 @(negedge clk);#1;
 if(k%7==0) begin valid=0;@(negedge clk);#1;end
 end
 valid=0;repeat(5) @(negedge clk);#1;
 if(received!=256) $fatal(1,"FM count");
 $display("PASS FM products 256 records");$finish;
 end
endmodule
