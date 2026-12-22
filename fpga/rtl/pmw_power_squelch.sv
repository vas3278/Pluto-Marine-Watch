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

// Standard emits each dense route once per FFT frame (up to 36 adjacent,
// distinct routes). Retimed read/modify/write; a route must not recur until
// its prior state has committed. A violation is latched as a receiver fault.
module pmw_power_squelch_pipelined #(
 parameter integer W=7,N=36,HOP=256,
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
 output reg [57:0] block_power_sum,noise_power_sum,
 output reg active,event_start,event_end,gap_detected,sequence_fault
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

 typedef struct packed {
   logic [W-1:0] route_id;
   logic [63:0] frame_tag;
   logic [CW-1:0] samples;
   logic [ATW-1:0] attack;
   logic [HAW-1:0] quiet;
   logic was_seen, was_active, is_contiguous;
 } metric_tag;
 metric_tag tag_read,tag_align,tag_sum,tag_delta,tag_limit,tag_finish;
 reg [5:0] valid_pipe;
 reg [63:0] previous_tag,expected_previous;
 reg [48:0] sample_read,sample_align;
 reg [57:0] power_read,power_align,noise_read,noise_align,noise_sum,noise_delta,noise_limit,noise_finish;
 reg [57:0] value_sum,value_delta,value_limit,value_finish;
 (* use_dsp="yes" *) reg signed [58:0] delta_value;
 reg delta_nonzero,below_limit,below_finish,above_finish,adapt_finish;
 (* use_dsp="yes" *) reg signed [55:0] step_toward_zero;
 reg signed [55:0] noise_adjustment;
 (* use_dsp="yes" *) reg [64:0] open_high,open_low,open_limit;
 wire [64:0] noise_pad={7'd0,noise_sum};
 // Negative delta is floored by the signed slice. Correct a remainder
 // toward zero, except -7..-1 must retain the minimum step of -1.
 // Positive deltas use /64. Full signed 59-bit delta and signed 56-bit
 // quotient cover every 58-bit accumulator value, including extremes.
 wire [55:0] negative_floor=delta_value[58:3];
 wire negative_remainder=|delta_value[2:0];
 wire negative_correction=negative_remainder && !(&negative_floor);
 wire [55:0] step_floor=delta_value[58]?negative_floor:{3'd0,delta_value[58:6]};
 wire [W-1:0] commit_id=tag_finish.route_id;
 wire route_conflict=(valid_pipe[0]&&bin==tag_read.route_id)||
   (valid_pipe[1]&&bin==tag_align.route_id)||(valid_pipe[2]&&bin==tag_sum.route_id)||
   (valid_pipe[3]&&bin==tag_delta.route_id)||(valid_pipe[4]&&bin==tag_limit.route_id)||
   (valid_pipe[5]&&bin==tag_finish.route_id);
 always @(posedge clk) begin
   if(rst) begin
     seen<=0;active_state<=0;valid_pipe<=0;sequence_fault<=0;
     metric_valid<=0;active<=0;event_start<=0;event_end<=0;gap_detected<=0;
   end else begin
     if(valid&&(bin>=N||route_conflict)) sequence_fault<=1;
     valid_pipe<={valid_pipe[4:0],valid&&bin<N&&!route_conflict};
     if(valid&&bin<N&&!route_conflict) begin
       tag_read.route_id<=bin;tag_read.frame_tag<=frame_index;
       tag_read.was_seen<=seen[bin];tag_read.was_active<=active_state[bin];
       tag_read.samples<=sample_count[bin];tag_read.attack<=attack_count[bin];
       tag_read.quiet<=quiet_count[bin];
       tag_read.is_contiguous<=0;
       previous_tag<=prior_frame[bin];expected_previous<=frame_index-HOP;
       sample_read<=sample_power;power_read<=power_acc[bin];noise_read<=noise_est[bin];
     end
     if(valid_pipe[0]) begin
       tag_align<=tag_read;
       tag_align.is_contiguous<=tag_read.was_seen&&previous_tag==expected_previous;
       sample_align<=sample_read;power_align<=power_read;noise_align<=noise_read;
     end
     if(valid_pipe[1]) begin
       tag_sum<=tag_align;
       if(!tag_align.is_contiguous) begin
         tag_sum.samples<=0;tag_sum.attack<=0;tag_sum.quiet<=0;
       end
       value_sum<=(tag_align.is_contiguous?power_align:58'd0)+sample_align;
       noise_sum<=tag_align.is_contiguous?noise_align:NOISE_INIT;
     end
     if(valid_pipe[2]) begin
       tag_delta<=tag_sum; value_delta<=value_sum; noise_delta<=noise_sum;
       open_high<=(noise_pad<<6)+(noise_pad<<5);
       open_low<=(noise_pad<<2)+noise_pad;
       delta_value<=$signed({1'b0,value_sum})-$signed({1'b0,noise_sum});
     end
     if(valid_pipe[3]) begin
       tag_limit<=tag_delta;value_limit<=value_delta;noise_limit<=noise_delta;
       open_limit<=open_high+open_low;
       below_limit<=({7'd0,value_delta}<<1)<=open_low;
       delta_nonzero<=delta_value!=0;
       step_toward_zero<=step_floor+{55'd0,(delta_value[58]&&negative_correction)};
     end
     if(valid_pipe[4]) begin
       tag_finish<=tag_limit;value_finish<=value_limit;noise_finish<=noise_limit;
       above_finish<=({7'd0,value_limit}<<4)>=open_limit;
       below_finish<=below_limit;
       adapt_finish<=delta_nonzero&&value_limit!=0;
       noise_adjustment<=step_toward_zero==0?56'sd1:step_toward_zero;
     end
     metric_valid<=0;event_start<=0;event_end<=0;gap_detected<=0;
     if(valid_pipe[5]) begin
       seen[commit_id]<=1;prior_frame[commit_id]<=tag_finish.frame_tag;
       if(!tag_finish.is_contiguous) begin
         active_state[commit_id]<=0;attack_count[commit_id]<=0;quiet_count[commit_id]<=0;noise_est[commit_id]<=NOISE_INIT;
         gap_detected<=tag_finish.was_seen;event_end<=tag_finish.was_seen&&tag_finish.was_active;
         metric_bin<=commit_id;metric_frame<=tag_finish.frame_tag;active<=0;
       end
       if(tag_finish.samples==BLOCK_SAMPLES-1) begin
         sample_count[commit_id]<=0;power_acc[commit_id]<=0;
         metric_valid<=1;metric_bin<=commit_id;metric_frame<=tag_finish.frame_tag;
         block_power_sum<=value_finish;noise_power_sum<=noise_finish;
         active<=tag_finish.is_contiguous&&tag_finish.was_active;
         if(tag_finish.is_contiguous&&tag_finish.was_active) begin
           if(below_finish) begin
             if(tag_finish.quiet==HANG_BLOCKS-1) begin
               active_state[commit_id]<=0;active<=0;event_end<=1;quiet_count[commit_id]<=0;attack_count[commit_id]<=0;
             end else quiet_count[commit_id]<=tag_finish.quiet+1'b1;
           end else quiet_count[commit_id]<=0;
         end else if(above_finish) begin
           if(tag_finish.attack==ATTACK_BLOCKS-1) begin
             active_state[commit_id]<=1;active<=1;event_start<=1;attack_count[commit_id]<=0;quiet_count[commit_id]<=0;
           end else attack_count[commit_id]<=tag_finish.attack+1'b1;
         end else begin
           attack_count[commit_id]<=0;
           if(below_finish&&adapt_finish) noise_est[commit_id]<=noise_finish+{{2{noise_adjustment[55]}},noise_adjustment};
         end
       end else begin sample_count[commit_id]<=tag_finish.samples+1'b1;power_acc[commit_id]<=value_finish;end
     end
   end
 end
endmodule
