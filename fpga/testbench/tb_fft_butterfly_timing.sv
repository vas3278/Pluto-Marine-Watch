module tb_fft_butterfly_timing;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,in_valid=0;
 reg signed [23:0] ar=0,ai=0,br=0,bi=0;
 reg signed [17:0] wr=0,wi=0;
 wire nv,ov;
 wire signed [23:0] n0r,n0i,n1r,n1i,o0r,o0i,o1r,o1i;
 wire [2:0] ns,os;
 pmw_fft_butterfly reference(.clk(clk),.rst(rst),.in_valid(in_valid),.ar(ar),.ai(ai),.br(br),.bi(bi),
 .wr(wr),.wi(wi),.out_valid(ov),.y0r(o0r),.y0i(o0i),.y1r(o1r),.y1i(o1i),.saturation_count(os));
 pmw_fft_butterfly #(.TIMING_PIPE(1)) dut(.clk(clk),.rst(rst),.in_valid(in_valid),.ar(ar),.ai(ai),.br(br),.bi(bi),
 .wr(wr),.wi(wi),.out_valid(nv),.y0r(n0r),.y0i(n0i),.y1r(n1r),.y1i(n1i),.saturation_count(ns));
 reg [3:0] old_valid;
 reg [98:0] old_data[0:3];
 integer k,checked=0,saturated=0;
 always @(posedge clk) begin
 if(rst) old_valid<=0;
 else begin
 if(nv!==old_valid[3] || (nv && {n0r,n0i,n1r,n1i,ns}!==old_data[3]))
 $fatal(1,"timing butterfly mismatch %0d",checked);
 if(nv) begin checked=checked+1;saturated=saturated+int'(ns);end
 old_valid<={old_valid[2:0],ov};
 old_data[0]<={o0r,o0i,o1r,o1i,os};
 old_data[1]<=old_data[0];old_data[2]<=old_data[1];old_data[3]<=old_data[2];
 end
 end
 initial begin
 repeat(3) @(negedge clk);rst=0;
 for(k=0;k<1024;k=k+1) begin
 in_valid=k%7!=6;ar=$random;ai=$random;br=$random;bi=$random;wr=$random;wi=$random;
 case(k)
 0:begin ar=0;ai=0;br=1;bi=0;wr=32768;wi=-32768;end
 1:begin ar=0;ai=0;br=-1;bi=0;wr=32768;wi=-32768;end
 2:begin ar=24'sh7fffff;ai=24'sh800000;br=24'sh800000;bi=24'sh800000;wr=18'sh20000;wi=18'sh20000;end
 3:begin ar=24'sh800000;ai=24'sh7fffff;br=24'sh7fffff;bi=24'sh7fffff;wr=18'sh20000;wi=18'sh1ffff;end
 endcase
 @(negedge clk);
 end
 in_valid=0;repeat(8) @(negedge clk);
 if(checked!=878||saturated==0) $fatal(1,"FFT timing test coverage %0d %0d",checked,saturated);
 $display("PASS timing butterfly %0d bit-exact with %0d saturated outputs; extra latency 4",checked,saturated);
 $finish;
 end
endmodule
