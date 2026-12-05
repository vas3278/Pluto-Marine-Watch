// Functional end-to-end channelizer. Input bursts must stop while a frame is processed.
// Sticky error reports overlapping FIR frames; this is not the real-time core.
module pmw_channelizer_ref #(
 parameter integer N=256,LANES=4,TAPS=16,SHIFT=8,W=$clog2(N),
 parameter COEFF_FILE="fir.mem",TWIDDLE_FILE="twiddle.mem",
 parameter [N-1:0] MASK={N{1'b1}}
)(
 input wire clk,rst,write_valid,
 input wire [31:0] write_iq,
 input wire ready,
 output wire valid,
 output wire [W-1:0] bin,
 output wire signed [23:0] out_i,out_q,
 output reg [63:0] output_frame,
 output wire done,error
);
 wire overflow,fvalid,fdone,backend_busy,backend_error;
 wire [$clog2(N/LANES)-1:0] group_index;
 wire [LANES*48-1:0] si,sq;
 wire [63:0] frame_index;
 reg signed [47:0] pi[0:N-1],pq[0:N-1];
 reg loading,launch,overlap;
 reg [W-1:0] cursor;
 integer l;
 pmw_fir_frontend #(.BINS(N),.LANES(LANES),.TAPS(TAPS),.COEFF_FILE(COEFF_FILE)) fir(
 .clk(clk),.rst(rst),.write_valid(write_valid),.write_iq(write_iq),
 .overflow(overflow),.result_valid(fvalid),.result_group(group_index),
 .sums_i(si),.sums_q(sq),.frame_index(frame_index),.frame_done(fdone));
 pmw_pfb_backend #(.N(N),.SHIFT(SHIFT),.MASK(MASK),.TWIDDLE_FILE(TWIDDLE_FILE)) backend(
 .clk(clk),.rst(rst),.load(loading),.start(launch),.phase_address(cursor),
 .sum_i(pi[cursor]),.sum_q(pq[cursor]),.frame_start_index(output_frame),
 .ready(ready),.busy(backend_busy),.valid(valid),.done(done),.error(backend_error),
 .bin(bin),.out_i(out_i),.out_q(out_q));
 assign error=overflow||overlap||backend_error;
 always @(posedge clk) begin
 if(rst) begin loading<=0;launch<=0;overlap<=0;cursor<=0;output_frame<=0;end
 else begin
 launch<=0;
 if(fvalid) begin
 if(loading||launch||backend_busy) overlap<=1;
 else for(l=0;l<LANES;l=l+1) begin
 pi[group_index*LANES+l]<=si[l*48+:48];
 pq[group_index*LANES+l]<=sq[l*48+:48];
 end
 end
 if(fdone && !loading && !launch && !backend_busy) begin
 loading<=1;cursor<=0;output_frame<=frame_index;
 end
 if(loading) begin
 if(cursor==N-1) begin loading<=0;launch<=1;end
 else cursor<=cursor+1'b1;
 end
 end
 end
endmodule
