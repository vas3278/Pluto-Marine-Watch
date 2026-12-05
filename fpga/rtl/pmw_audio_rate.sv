// Shared audio resampling admission scheduler, 8/25 ratio.
// Each channel has independent tick state. On a gap, restart its epoch.
// The phase index addresses one of eight polyphase FIR coefficient sets.
module pmw_audio_rate #(
 parameter integer W=9,N=1<<W,HOP=N/2
)(
 input wire clk,rst,valid,
 input wire [W-1:0] bin,
 input wire [63:0] frame_index,
 output reg out_valid,
 output reg [W-1:0] out_bin,
 output reg [63:0] out_frame,
 output reg [2:0] fir_phase,
 output reg discontinuity
);
 reg [N-1:0] seen;
 reg [4:0] ticks[0:N-1];
 reg [63:0] last_frame[0:N-1];
 wire contiguous=seen[bin]&&(frame_index-last_frame[bin]==HOP);
 wire [4:0] tick_now=contiguous?ticks[bin]:5'd0;
 always @(posedge clk) begin
 if(rst) begin seen<=0;out_valid<=0;discontinuity<=0;end
 else begin
 out_valid<=0;discontinuity<=0;
 if(valid) begin
 seen[bin]<=1;last_frame[bin]<=frame_index;
 discontinuity<=seen[bin]&&!contiguous;
 if(tick_now<8) begin
 out_valid<=1;out_bin<=bin;out_frame<=frame_index;fir_phase<=tick_now[2:0];
 ticks[bin]<=tick_now+5'd17;
 end else ticks[bin]<=tick_now-5'd8;
 end
 end
 end
endmodule
