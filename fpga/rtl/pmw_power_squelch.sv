// Shared adaptive power squelch. One input per clock, independent channel state.
// Power estimates use linear units, not calibrated dBFS. 500 samples = 10 ms.
// Open threshold 8 dB (6.3125x); close threshold 4 dB (2.5x).
// Attack 30 ms, hang 500 ms. Noise estimate frozen while signal is suspected.
module pmw_power_squelch #(
 parameter integer W=9,N=1<<W,HOP=N/2,
 parameter integer BLOCK_SAMPLES=500,ATTACK_BLOCKS=3,HANG_BLOCKS=50,
 parameter [48:0] INITIAL_NOISE=49'd4096
)(
 input wire clk,rst,valid,
 input wire [W-1:0] bin,
 input wire [63:0] frame_index,
 input wire [48:0] sample_power,
 output reg metric_valid,
 output reg [W-1:0] metric_bin,
 output reg [63:0] metric_frame,
 output reg [57:0] block_power_sum,
 output reg [57:0] noise_power_sum,
 output reg active,
 output reg event_start,event_end,gap_detected
);
 localparam integer CW=$clog2(BLOCK_SAMPLES+1);
 localparam integer ATW=$clog2(ATTACK_BLOCKS+1);
 localparam integer HAW=$clog2(HANG_BLOCKS+1);
 localparam [57:0] NOISE_INIT=INITIAL_NOISE*BLOCK_SAMPLES;
 reg [N-1:0] seen,active_state;
 reg [63:0] prior_frame[0:N-1];
 reg [CW-1:0] sample_count[0:N-1];
 reg [ATW-1:0] attack_count[0:N-1];
 reg [HAW-1:0] quiet_count[0:N-1];
 reg [57:0] power_acc[0:N-1],noise_est[0:N-1];
 wire contiguous=seen[bin]&&(frame_index-prior_frame[bin]==HOP);
 wire [CW-1:0] count_now=contiguous?sample_count[bin]:0;
 wire [57:0] sum_now=(contiguous?power_acc[bin]:58'd0)+sample_power;
 wire [57:0] noise_now=contiguous?noise_est[bin]:NOISE_INIT;
 wire was_active=contiguous&&active_state[bin];
 wire [ATW-1:0] attack_now=contiguous?attack_count[bin]:0;
 wire [HAW-1:0] quiet_now=contiguous?quiet_count[bin]:0;
 wire [64:0] signal_scaled={7'b0,sum_now}<<4;
 wire [64:0] noise_scaled={7'b0,noise_now};
 wire above_open=signal_scaled>=((noise_scaled<<6)+(noise_scaled<<5)+(noise_scaled<<2)+noise_scaled);
 wire below_close=({7'b0,sum_now}<<1)<=((noise_scaled<<2)+noise_scaled);
 wire [57:0] noise_step_up=(sum_now-noise_now)>>6;
 wire [57:0] noise_step_down=(noise_now-sum_now)>>3;
 always @(posedge clk) begin
 if(rst) begin
 seen<=0;active_state<=0;metric_valid<=0;active<=0;
 event_start<=0;event_end<=0;gap_detected<=0;
 end else begin
 metric_valid<=0;event_start<=0;event_end<=0;gap_detected<=0;
 if(valid) begin
 seen[bin]<=1;prior_frame[bin]<=frame_index;
 if(!contiguous) begin
 active_state[bin]<=0;attack_count[bin]<=0;quiet_count[bin]<=0;noise_est[bin]<=NOISE_INIT;
 gap_detected<=seen[bin];event_end<=seen[bin]&&active_state[bin];
 metric_bin<=bin;metric_frame<=frame_index;active<=0;
 end
 if(count_now==BLOCK_SAMPLES-1) begin
 sample_count[bin]<=0;power_acc[bin]<=0;
 metric_valid<=1;metric_bin<=bin;metric_frame<=frame_index;
 block_power_sum<=sum_now;noise_power_sum<=noise_now;active<=was_active;
 if(was_active) begin
 if(below_close) begin
 if(quiet_now==HANG_BLOCKS-1) begin
 active_state[bin]<=0;active<=0;event_end<=1;quiet_count[bin]<=0;attack_count[bin]<=0;
 end else quiet_count[bin]<=quiet_now+1'b1;
 end else quiet_count[bin]<=0;
 end else if(above_open) begin
 if(attack_now==ATTACK_BLOCKS-1) begin
 active_state[bin]<=1;active<=1;event_start<=1;attack_count[bin]<=0;quiet_count[bin]<=0;
 end else attack_count[bin]<=attack_now+1'b1;
 end else begin
 attack_count[bin]<=0;
 if(below_close&&sum_now!=0) begin
 if(sum_now>noise_now) noise_est[bin]<=noise_now+(noise_step_up==0?58'd1:noise_step_up);
 else if(sum_now<noise_now) noise_est[bin]<=noise_now-(noise_step_down==0?58'd1:noise_step_down);
 end
 end
 end else begin sample_count[bin]<=count_now+1'b1;power_acc[bin]<=sum_now;end
 end
 end
 end
endmodule
