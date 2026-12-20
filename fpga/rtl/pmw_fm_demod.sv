// Shared multichannel NFM discriminator. Output signed Q15 audio before lowpass.
// +/-5 kHz deviation at 50 ksample/s corresponds to +/-32767.
// Fixed-point gain 5/128; symmetric rounding and saturation.
module pmw_fm_demod #(
 parameter integer W=9,N=1<<W,HOP=N/2,
 parameter integer FOLDED_PHASE=0
)(
 input wire clk,rst,valid,
 input wire [W-1:0] bin,
 input wire [63:0] frame_index,
 input wire signed [23:0] iq_i,iq_q,
 output wire out_valid,out_phase_valid,
 output wire [W-1:0] out_bin,
 output wire [63:0] out_frame,
 output wire [48:0] out_power,
 output wire signed [15:0] audio,
 output wire overflow
);
 wire pv,pg;
 wire [W-1:0] pb;
 wire [63:0] pf;
 wire signed [48:0] dot,cross_product;
 wire [48:0] power;
 wire signed [23:0] phase;
 pmw_fm_products #(.W(W),.N(N),.HOP(HOP)) products(
 .clk(clk),.rst(rst),.valid(valid),.bin(bin),.frame_index(frame_index),
 .iq_i(iq_i),.iq_q(iq_q),.out_valid(pv),.phase_valid(pg),.out_bin(pb),
 .out_frame(pf),.dot(dot),.cross_product(cross_product),.power(power));
 generate if(FOLDED_PHASE) begin: folded_phase
 pmw_fm_phase_folded #(.W(W)) angle(
 .clk(clk),.rst(rst),.valid(pv),.phase_valid(pg),.bin(pb),.frame_index(pf),
 .dot(dot),.cross_product(cross_product),.power(power),.out_valid(out_valid),
 .out_phase_valid(out_phase_valid),.out_bin(out_bin),.out_frame(out_frame),
 .phase(phase),.out_power(out_power),.overflow(overflow));
 end else begin: legacy_phase
 pmw_fm_phase #(.W(W)) angle(
 .clk(clk),.rst(rst),.valid(pv),.phase_valid(pg),.bin(pb),.frame_index(pf),
 .dot(dot),.cross_product(cross_product),.power(power),.out_valid(out_valid),
 .out_phase_valid(out_phase_valid),.out_bin(out_bin),.out_frame(out_frame),
 .phase(phase),.out_power(out_power));
 assign overflow=0;
 end endgenerate
 // phase units pi=4194304. 5 kHz gives phase=838861.
 // Q15 gain approximately 5/128 (0.0390625).
 wire signed [27:0] extended=phase;
 wire signed [27:0] product=(extended<<<2)+extended;
 wire signed [27:0] magnitude=product<0?-product:product;
 wire signed [27:0] rounded=(magnitude+28'sd64)>>>7;
 wire signed [27:0] scaled=product<0?-rounded:rounded;
 assign audio=!out_phase_valid?16'sd0:
 scaled>32767?16'sd32767:scaled< -32768?16'sh8000:scaled[15:0];
endmodule
