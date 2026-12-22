// Shared multichannel NFM discriminator. Output signed Q15 audio before lowpass.
// +/-5 kHz deviation at 50 ksample/s corresponds to +/-32767.
// Fixed-point gain 5/128; symmetric rounding and saturation.
module pmw_fm_demod #(
 parameter integer W=9,N=1<<W,HOP=N/2,
 parameter integer FOLDED_PHASE=0,POWER_OUTPUT=1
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
 pmw_fm_products #(.W(W),.N(N),.HOP(HOP),.POWER_OUTPUT(POWER_OUTPUT)) products(
 .clk(clk),.rst(rst),.valid(valid),.bin(bin),.frame_index(frame_index),
 .iq_i(iq_i),.iq_q(iq_q),.out_valid(pv),.phase_valid(pg),.out_bin(pb),
 .out_frame(pf),.dot(dot),.cross_product(cross_product),.power(power));
 generate if(FOLDED_PHASE) begin: folded_phase
 wire phase_sample_valid,phase_good;
 wire [W-1:0] phase_bin;
 wire [63:0] phase_frame;
 wire [48:0] phase_power;
 pmw_fm_phase_folded #(.W(W)) angle(
 .clk(clk),.rst(rst),.valid(pv),.phase_valid(pg),.bin(pb),.frame_index(pf),
 .dot(dot),.cross_product(cross_product),.power(power),.out_valid(phase_sample_valid),
 .out_phase_valid(phase_good),.out_bin(phase_bin),.out_frame(phase_frame),
 .phase(phase),.out_power(phase_power),.overflow(overflow));
 // Three fixed-latency stages. A phase-invalid sample still advances audio
 // history with zero; sidebands move with the sample rather than the CORDIC.
 reg [2:0] sample_valid_pipe,good_pipe;
 reg [W+112:0] sample_tags[0:2];
 wire signed [27:0] phase_extended=phase;
 (* keep = "true" *) reg signed [27:0] gain_product;
 reg signed [20:0] gain_rounded;
 (* keep = "true" *) reg signed [15:0] gain_audio;
 // Bias 64 on positive values and 63 on negative ones gives ties away
 // from zero with arithmetic floor shift. Signed24 * 5 plus bias fits 28.
 wire signed [27:0] biased_product=gain_product+
     (gain_product[27]?28'sd63:28'sd64);
 always @(posedge clk) begin
   if(rst) begin
     sample_valid_pipe<=0;
     good_pipe<=0;
     gain_audio<=0;
   end else begin
     sample_valid_pipe<={sample_valid_pipe[1:0],phase_sample_valid};
     good_pipe<={good_pipe[1:0],phase_sample_valid&&phase_good};
     if(phase_sample_valid) begin
       sample_tags[0]<={phase_bin,phase_frame,phase_power};
       gain_product<=(phase_extended<<<2)+phase_extended;
     end
     if(sample_valid_pipe[0]) begin
       sample_tags[1]<=sample_tags[0];
       gain_rounded<=biased_product>>>7;
     end
     if(sample_valid_pipe[1]) begin
       sample_tags[2]<=sample_tags[1];
     end
     gain_audio<=!good_pipe[1]?16'sd0:
         gain_rounded > 21'sd32767 ? 16'sd32767 :
         gain_rounded < -21'sd32768 ? 16'sh8000 : gain_rounded[15:0];
   end
 end
 assign out_valid=sample_valid_pipe[2];
 assign out_phase_valid=good_pipe[2];
 assign {out_bin,out_frame,out_power}=sample_tags[2];
 assign audio=gain_audio;
 end else begin: legacy_phase
 pmw_fm_phase #(.W(W)) angle(
 .clk(clk),.rst(rst),.valid(pv),.phase_valid(pg),.bin(pb),.frame_index(pf),
 .dot(dot),.cross_product(cross_product),.power(power),.out_valid(out_valid),
 .out_phase_valid(out_phase_valid),.out_bin(out_bin),.out_frame(out_frame),
 .phase(phase),.out_power(out_power));
 assign overflow=0;
 // phase units pi=4194304. 5 kHz gives phase=838861.
 // Q15 gain approximately 5/128 (0.0390625).
 wire signed [27:0] extended=phase;
 wire signed [27:0] product=(extended<<<2)+extended;
 wire signed [27:0] magnitude=product<0?-product:product;
 wire signed [27:0] rounded=(magnitude+28'sd64)>>>7;
 wire signed [27:0] scaled=product<0?-rounded:rounded;
 assign audio=!out_phase_valid?16'sd0:
 scaled>32767?16'sd32767:scaled< -32768?16'sh8000:scaled[15:0];
 end endgenerate
endmodule
