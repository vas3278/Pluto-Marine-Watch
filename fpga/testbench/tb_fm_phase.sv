module tb_fm_phase;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,valid=0,phase_valid;
 reg [8:0] bin;
 reg [63:0] frame_index;
 reg signed [48:0] dot,cross_product;
 reg [48:0] power;
 wire out_valid,out_phase_valid;
 wire [8:0] out_bin;
 wire [63:0] out_frame;
 wire signed [23:0] phase;
 wire [48:0] out_power;
 pmw_fm_phase dut(.*);
 integer fi,fo,rc,k,received=0,eb,ef,eg,ep,delta;
 reg signed [63:0] d,c;
 reg [63:0] p;
 always @(negedge clk) if(!rst&&out_valid) begin
 rc=$fscanf(fo,"%d %d %d %d %d",eb,ef,eg,ep,p);
 delta=$signed(phase)-ep;
 if(delta>4194304) delta=delta-8388608;
 if(delta< -4194304) delta=delta+8388608;
 if(rc!=5||out_bin!=eb||out_frame!=ef||out_phase_valid!=eg||out_power!=p||delta>32||delta< -32)
 $fatal(1,"CORDIC mismatch %0d phase=%d expected=%d",received,phase,ep);
 received=received+1;
 end
 integer ib,ig,ifr,rr;
 reg [63:0] ip;
 initial begin
 fi=$fopen("phase_input.txt","r");fo=$fopen("phase_expected.txt","r");
 if(!fi||!fo) $fatal(1,"vectors");
 repeat(2) @(negedge clk);#1;rst=0;
 for(k=0;k<256;k=k+1) begin
 rr=$fscanf(fi,"%d %d %d %d %d %d",ib,ifr,ig,d,c,ip);
 if(rr!=6) $fatal(1,"input");
 valid=1;bin=ib;frame_index=ifr;phase_valid=ig;dot=d;cross_product=c;power=ip;
 @(negedge clk);#1;
 end
 valid=0;repeat(25) @(negedge clk);#1;
 if(received!=256) $fatal(1,"count");
 $display("PASS CORDIC 256 vectors");$finish;
 end
endmodule
