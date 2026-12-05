// Standalone channelizer synthesis top, not an ADALM-Pluto board design.
module pmw_channelizer_synth(
 input wire clk,rst,write_valid,ready,
 input wire [31:0] write_iq,
 output wire valid,done,error,
 output wire [8:0] bin,
 output wire signed [23:0] out_i,out_q,
 output wire [63:0] output_frame
);
 `include "profile.vh"
 wire [$clog2(N)-1:0] channel_bin;
 assign bin=channel_bin;
 pmw_channelizer_stream #(.N(N),.SHIFT(SHIFT),.MASK(MASK),
 .COEFF_FILE("fir.mem"),.TWIDDLE_FILE("twiddle.mem")) core(
 .clk(clk),.rst(rst),.write_valid(write_valid),.write_iq(write_iq),.ready(ready),
 .valid(valid),.done(done),.error(error),.bin(channel_bin),
 .out_i(out_i),.out_q(out_q),.output_frame(output_frame));
endmodule
