// Functional polyphase audio resampler reference, 50 kHz -> 16 kHz.
// Parallel combinational FIR is an arithmetic baseline, not a resource-efficient core.
// History is independently reset on a channel discontinuity.
module pmw_audio_fir_ref #(
 parameter integer W=9,N=1<<W,HOP=N/2,TAPS=65,
 parameter COEFF_FILE="audio.mem"
)(
 input wire clk,rst,valid,
 input wire [W-1:0] bin,
 input wire [63:0] frame_index,
 input wire signed [15:0] audio_in,
 output reg out_valid,
 output reg [W-1:0] out_bin,
 output reg [63:0] out_frame,
 output reg signed [15:0] audio_out,
 output reg gap_detected
);
 reg [N-1:0] seen;
 reg [4:0] tick_state[0:N-1];
 reg [63:0] last_frame[0:N-1];
 reg [6:0] history_count[0:N-1];
 reg signed [15:0] history_mem[0:N-1][0:TAPS-2];
 reg signed [15:0] coeff_mem[0:8*TAPS-1];
 initial $readmemh(COEFF_FILE,coeff_mem);
 wire contiguous=seen[bin]&&(frame_index-last_frame[bin]==HOP);
 wire [4:0] tick_now=contiguous?tick_state[bin]:5'd0;
 wire [6:0] count_now=contiguous?history_count[bin]:7'd0;
 reg signed [47:0] accum,rounded,magnitude;
 integer tap_idx;
 always @* begin
 accum=$signed(audio_in)*$signed(coeff_mem[tick_now[2:0]*TAPS]);
 for(tap_idx=1;tap_idx<TAPS;tap_idx=tap_idx+1)
 if(tap_idx<=count_now)
 accum=accum+$signed(history_mem[bin][tap_idx-1])*$signed(coeff_mem[tick_now[2:0]*TAPS+tap_idx]);
 magnitude=accum<0?-accum:accum;
 rounded=(magnitude+48'sd16384)>>>15;
 if(accum<0) rounded=-rounded;
 end
 integer hist_idx;
 always @(posedge clk) begin
 if(rst) begin seen<=0;out_valid<=0;gap_detected<=0;end
 else begin
 out_valid<=0;gap_detected<=0;
 if(valid) begin
 seen[bin]<=1;last_frame[bin]<=frame_index;
 gap_detected<=seen[bin]&&!contiguous;
 history_count[bin]<=count_now<TAPS-1?count_now+1'b1:count_now;
 for(hist_idx=TAPS-2;hist_idx>0;hist_idx=hist_idx-1)
 history_mem[bin][hist_idx]<=history_mem[bin][hist_idx-1];
 history_mem[bin][0]<=audio_in;
 if(tick_now<8) begin
 out_valid<=1;out_bin<=bin;out_frame<=frame_index;
 audio_out<=rounded>32767?16'sd32767:rounded< -32768?16'sh8000:rounded[15:0];
 tick_state[bin]<=tick_now+5'd17;
 end else tick_state[bin]<=tick_now-5'd8;
 end
 end
 end
endmodule
