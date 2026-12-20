module tb_fft_banked;
 parameter N=256,TIMING_PIPE=0;
 localparam W=$clog2(N);
 reg clk=0;always #5 clk=~clk;
 reg rst=1,load=0,start=0;
 reg [W-1:0] load_address,read_address;
 reg signed [23:0] load_i,load_q;
 wire signed [23:0] read_i,read_q;
 wire busy,done,error;
 pmw_fft_banked #(.N(N),.TIMING_PIPE(TIMING_PIPE),.TWIDDLE_FILE("marine_twiddle.mem")) dut(.*);
 integer fd,k,rc,ri,rq,ei,eq,cycles;
 initial begin
 fd=$fopen("pipeline.txt","r");if(!fd) $fatal(1,"vectors");
 repeat(2) @(negedge clk);rst=0;
 for(k=0;k<N;k=k+1) begin
 rc=$fscanf(fd,"%d %d",ri,rq);if(rc!=2) $fatal(1,"input");
 load=1;load_address=k;load_i=ri;load_q=rq;@(negedge clk);
 end
 load=0;start=1;@(negedge clk);start=0;cycles=0;
 while(!done) begin @(negedge clk);cycles=cycles+1;if(error||cycles>1300) $fatal(1,"bank conflict or budget");end
 for(k=0;k<N;k=k+1) begin
 rc=$fscanf(fd,"%d %d",ei,eq);read_address=k;@(negedge clk);
 if(error||rc!=2||read_i!==ei||read_q!==eq) $fatal(1,"banked FFT bin %d",k);
 end
 if(TIMING_PIPE && (N!=512||cycles+N+36>=2000)) $fatal(1,"Standard FFT frame budget");
 $display("PASS banked FFT N=%d pipe=%0d cycles=%d",N,TIMING_PIPE,cycles);$finish;
 end
endmodule
