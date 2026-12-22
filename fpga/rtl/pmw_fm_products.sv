// Shared complex FM discriminator front end, independent history per FFT bin.
// Products are exact signed integers; angle conversion is a separate stage.
// A missing frame invalidates the discriminator for that bin, but updates history.
module pmw_fm_products #(
 parameter integer W=9,N=1<<W,HOP=N/2,POWER_OUTPUT=1
)(
 input wire clk,rst,valid,
 input wire [W-1:0] bin,
 input wire [63:0] frame_index,
 input wire signed [23:0] iq_i,iq_q,
 output reg out_valid,phase_valid,
 output reg [W-1:0] out_bin,
 output reg [63:0] out_frame,
 output reg signed [48:0] dot,cross_product,
 output reg [48:0] power
);
 reg [N-1:0] seen;
 reg signed [23:0] prev_i[0:N-1],prev_q[0:N-1];
 reg [63:0] prev_frame[0:N-1];
 reg v0,good0;
 reg [W-1:0] b0;
 reg [63:0] f0;
 reg signed [23:0] i0,q0,pi0,pq0;
 reg signed [47:0] ii,qq,qi,iq,pp,rr;
 reg v1,good1;
 reg [W-1:0] b1;
 reg [63:0] f1;
 always @(posedge clk) begin
 if(rst) begin seen<=0;v0<=0;v1<=0;out_valid<=0;phase_valid<=0;end
 else begin
 v0<=valid;
 if(valid) begin
 b0<=bin;f0<=frame_index;i0<=iq_i;q0<=iq_q;
 pi0<=prev_i[bin];pq0<=prev_q[bin];
 good0<=seen[bin]&&(frame_index-prev_frame[bin]==HOP);
 prev_i[bin]<=iq_i;prev_q[bin]<=iq_q;prev_frame[bin]<=frame_index;seen[bin]<=1;
 end
 v1<=v0;
 if(v0) begin
 ii<=i0*pi0;qq<=q0*pq0;qi<=q0*pi0;iq<=i0*pq0;
 if(POWER_OUTPUT) begin pp<=i0*i0;rr<=q0*q0;end
 else begin pp<=0;rr<=0;end
 good1<=good0;b1<=b0;f1<=f0;
 end
 out_valid<=v1;
 if(v1) begin
 phase_valid<=good1;out_bin<=b1;out_frame<=f1;
 dot<=good1?($signed({ii[47],ii})+$signed({qq[47],qq})):49'sd0;
 cross_product<=good1?($signed({qi[47],qi})-$signed({iq[47],iq})):49'sd0;
 power<={1'b0,pp}+{1'b0,rr};
 end
 end
 end
endmodule
