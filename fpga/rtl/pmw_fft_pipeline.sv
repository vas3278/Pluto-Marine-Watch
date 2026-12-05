// Pipelined functional FFT, parallel lanes. Register-array memory baseline;
// banked BRAM implementation and timing closure remain separate tasks.
module pmw_fft_pipeline #(
 parameter integer N=256,LANES=1,W=$clog2(N),
 parameter TWIDDLE_FILE="twiddle.mem"
)(
 input wire clk,rst,load,start,
 input wire [W-1:0] load_address,read_address,
 input wire signed [23:0] load_i,load_q,
 output wire signed [23:0] read_i,read_q,
 output wire busy,done
);
 reg signed [23:0] mi[0:N-1],mq[0:N-1];
 reg [35:0] rom[0:N/2-1];
 initial $readmemh(TWIDDLE_FILE,rom);
 wire valid;
 wire [LANES*W-1:0] aa,bb,tw;
 wire [$clog2(W+1)-1:0] stage;
 reg v1,v2;
 wire [W-1:0] rev;
 genvar l,z;
 generate for(z=0;z<W;z=z+1) begin: reverse
 assign rev[z]=load_address[W-1-z];
 end endgenerate
 pmw_fft_schedule #(.N(N),.LANES(LANES)) scheduler(
 .clk(clk),.rst(rst),.start(start),.ready(1'b1),.drained(!v1&&!v2),
 .busy(busy),.done(done),.valid(valid),.stage(stage),.addr_a(aa),.addr_b(bb),.twiddle(tw));
 always @(posedge clk) begin
 if(rst) begin v1<=0;v2<=0;end
 else begin v1<=valid;v2<=v1;end
 end
 always @(posedge clk) if(!rst&&!busy&&load) begin mi[rev]<=load_i;mq[rev]<=load_q;end
 generate for(l=0;l<LANES;l=l+1) begin: lane
 wire [W-1:0] a=aa[l*W+:W],b=bb[l*W+:W],t=tw[l*W+:W];
 reg [W-1:0] a1,a2,b1,b2;
 wire ov;
 wire signed [23:0] yr0,yi0,yr1,yi1;
 wire [2:0] sat;
 pmw_fft_butterfly butterfly(.clk(clk),.rst(rst),.in_valid(valid),
 .ar(mi[a]),.ai(mq[a]),.br(mi[b]),.bi(mq[b]),.wr(rom[t][35:18]),.wi(rom[t][17:0]),
 .out_valid(ov),.y0r(yr0),.y0i(yi0),.y1r(yr1),.y1i(yi1),.saturation_count(sat));
 always @(posedge clk) begin
 if(valid) begin a1<=a;b1<=b;end
 if(v1) begin a2<=a1;b2<=b1;end
 if(!rst&&ov) begin mi[a2]<=yr0;mq[a2]<=yi0;mi[b2]<=yr1;mq[b2]<=yi1;end
 end
 end endgenerate
 assign read_i=mi[read_address];assign read_q=mq[read_address];
endmodule
