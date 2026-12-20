module tb_fm_demod;
 localparam W=3;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,valid=0;
 reg [W-1:0] bin;
 reg [63:0] frame_index;
 reg signed [23:0] iq_i,iq_q;
 wire out_valid,out_phase_valid,overflow;
 wire [W-1:0] out_bin;
 wire [63:0] out_frame;
 wire [48:0] out_power;
 wire signed [15:0] audio;
 pmw_fm_demod #(.W(W)) dut(.*);
 integer fi,fo,rc,k,received=0,eb,ef,eg,ea,delta;
 reg [63:0] ep;
 always @(negedge clk) if(!rst&&out_valid) begin
 rc=$fscanf(fo,"%d %d %d %d %d",eb,ef,eg,ea,ep);
 delta=$signed(audio)-ea;
 if(rc!=5||out_bin!=eb||out_frame!=ef||out_phase_valid!=eg||out_power!=ep||delta>3||delta< -3)
 $fatal(1,"FM demod mismatch %0d audio=%d expected=%d",received,audio,ea);
 received=received+1;
 end
 integer ib,ifr,ii,iq,rr;
 initial begin
 fi=$fopen("demod_input.txt","r");fo=$fopen("demod_expected.txt","r");
 if(!fi||!fo) $fatal(1,"vectors");
 repeat(2) @(negedge clk);#1;rst=0;
 for(k=0;k<1024;k=k+1) begin
 rr=$fscanf(fi,"%d %d %d %d",ib,ifr,ii,iq);
 if(rr!=4) $fatal(1,"input");
 valid=1;bin=ib;frame_index=ifr;iq_i=ii;iq_q=iq;
 @(negedge clk);#1;
 end
 valid=0;repeat(30) @(negedge clk);#1;
 if(received!=1024) $fatal(1,"count");
 $display("PASS multichannel FM demod 1024 records");$finish;
 end
endmodule
