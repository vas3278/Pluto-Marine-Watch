// Functional frame-level PFB backend. Not a real-time streaming implementation.
// Accepts FIR phase sums one at a time; frame_start_index must be aligned to N/2.
module pmw_pfb_backend #(
 parameter integer N=256,W=$clog2(N),SHIFT=8,FAST=0,
 parameter TWIDDLE_FILE="twiddle.mem",
 parameter [N-1:0] MASK={N{1'b1}}
)(
 input wire clk,rst,load,start,
 input wire [W-1:0] phase_address,
 input wire signed [47:0] sum_i,sum_q,
 input wire [63:0] frame_start_index,
 input wire ready,
 output wire busy,valid,
 output reg done,error,
 output wire [W-1:0] bin,
 output wire signed [23:0] out_i,out_q
);
 wire signed [23:0] scaled_i,scaled_q,raw_i,raw_q;
 wire sat_i,sat_q,fft_busy,fft_done;
 reg emitting,active,odd_frame;
 reg [W-1:0] cursor;
 pmw_phase_scale #(.SHIFT(SHIFT)) si(.value(sum_i),.scaled(scaled_i),.saturated(sat_i));
 pmw_phase_scale #(.SHIFT(SHIFT)) sq(.value(sum_q),.scaled(scaled_q),.saturated(sat_q));
 wire accept_start=start&&!active&&!load&&((frame_start_index%(N/2))==0);
 generate if(FAST) begin: fast_fft
 pmw_fft_pipeline #(.N(N),.LANES(N/256),.TWIDDLE_FILE(TWIDDLE_FILE)) fft(
 .clk(clk),.rst(rst),.load(load&&!active),.start(accept_start),
 .load_address(phase_address),.read_address(cursor),.load_i(scaled_i),.load_q(scaled_q),
 .read_i(raw_i),.read_q(raw_q),.busy(fft_busy),.done(fft_done));
 end else begin: reference_fft
 pmw_fft_core #(.N(N),.TWIDDLE_FILE(TWIDDLE_FILE)) fft(
 .clk(clk),.rst(rst),.load(load&&!active),.start(accept_start),
 .load_address(phase_address),.read_address(cursor),.load_i(scaled_i),.load_q(scaled_q),
 .read_i(raw_i),.read_q(raw_q),.busy(fft_busy),.done(fft_done));
 end endgenerate
 assign busy=active;
 assign bin=cursor;
 assign valid=emitting&&MASK[cursor];
 wire negate=odd_frame&&cursor[0];
 function automatic signed [23:0] neg_sat(input signed [23:0] x);
 begin neg_sat=(x==24'sh800000)?24'sh7fffff:-x;end
 endfunction
 assign out_i=negate?neg_sat(raw_i):raw_i;
 assign out_q=negate?neg_sat(raw_q):raw_q;
 always @(posedge clk) begin
 if(rst) begin active<=0;emitting<=0;odd_frame<=0;cursor<=0;done<=0;error<=0;end
 else begin
 done<=0;
 if((start&&!accept_start)||(load&&active)) error<=1;
 if(accept_start) begin active<=1;odd_frame<=frame_start_index[W-1];end
 if(fft_done) begin emitting<=1;cursor<=0;end
 if(emitting&&(!MASK[cursor]||ready)) begin
 if(cursor==N-1) begin emitting<=0;active<=0;done<=1;end
 else cursor<=cursor+1'b1;
 end
 end
 end
endmodule
