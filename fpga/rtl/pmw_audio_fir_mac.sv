// Four-lane audio resampler. Input history is circular; output jobs are queued.
// Channel IDs must be dense, unique, and in [0,CHANNELS).
module pmw_audio_fir_mac #(
 parameter integer CHANNELS=93,W=7,HOP=256,DEPTH=128,
 parameter COEFF_FILE="audio.mem"
)(
 input wire clk,rst,in_valid,
 output wire in_ready,
 input wire [W-1:0] channel_id,
 input wire [63:0] frame_index,
 input wire signed [15:0] audio_in,
 output reg out_valid,
 input wire out_ready,
 output reg [W-1:0] out_channel,
 output reg [63:0] out_frame,
 output reg signed [15:0] audio_out
);
 localparam integer QW=$clog2(DEPTH);
 reg [CHANNELS-1:0] seen;
 reg outstanding[0:CHANNELS-1];
 integer reset_idx;
 reg [63:0] last_frame[0:CHANNELS-1];
 reg [4:0] tick_state[0:CHANNELS-1];
 reg [6:0] history_count[0:CHANNELS-1];
 reg [6:0] write_pos[0:CHANNELS-1];
 // 128 entries per channel allow queued jobs to survive subsequent writes.
 reg signed [15:0] coeff_mem[0:519];
 initial $readmemh(COEFF_FILE,coeff_mem);
 reg [W-1:0] queue_channel[0:DEPTH-1];
 reg [63:0] queue_frame[0:DEPTH-1];
 reg [6:0] queue_pos[0:DEPTH-1],queue_count[0:DEPTH-1];
 reg [2:0] queue_phase[0:DEPTH-1];
 reg [QW:0] head_ptr,tail_ptr;
 wire contiguous=seen[channel_id]&&(frame_index-last_frame[channel_id]==HOP);
 wire [4:0] tick_now=contiguous?tick_state[channel_id]:0;
 wire [6:0] pos_now=seen[channel_id]?write_pos[channel_id]:0;
 wire [6:0] count_now=contiguous?history_count[channel_id]:0;
 wire queue_full=(tail_ptr-head_ptr)==DEPTH;
 // At most one outstanding convolution per channel; prevents history overwrite
 // under arbitrary downstream backpressure (including a discontinuity).
 assign in_ready=channel_id<CHANNELS && (outstanding[channel_id]==0) && (!queue_full||tick_now>=8);
 wire accept=in_valid&&in_ready;
 reg working;
 reg [W-1:0] job_channel;
 reg [63:0] job_frame;
 reg [6:0] job_pos,job_count,tap_base;
 reg [2:0] job_phase;
 reg signed [47:0] accumulator;
 reg signed [47:0] partial_sum,total_sum,abs_sum,rounded;
 // Four banks by circular position modulo four; one synchronous read per bank.
 reg [6:0] issue_base;
 reg read_valid;
 wire [6:0] issue_pos=job_pos-issue_base;
 wire [6:0] write_address=pos_now;
 wire [63:0] bank_data;
 reg [1:0] read_rotation;
 genvar b;
 generate for(b=0;b<4;b=b+1) begin: history_bank
 (* ram_style="block" *) reg signed [15:0] mem[0:CHANNELS*32-1];
 reg signed [15:0] q;
 wire [1:0] delta=issue_pos[1:0]-b;
 wire [6:0] read_pos=issue_pos-{5'b0,delta};
 always @(posedge clk) begin
 if(!rst && accept && write_address[1:0]==b)
 mem[{channel_id,write_address[6:2]}]<=audio_in;
 if(!rst && working && issue_base<=64)
 q<=mem[{job_channel,read_pos[6:2]}];
 end
 assign bank_data[b*16+:16]=q;
 end endgenerate
 always @(posedge clk) if(!rst && working && issue_base<=64)
 read_rotation<=issue_pos[1:0];
 integer lane_idx,tap_idx;
 reg [1:0] bank_idx;
 always @* begin
 partial_sum=0;tap_idx=0;bank_idx=0;
 for(lane_idx=0;lane_idx<4;lane_idx=lane_idx+1) begin
 tap_idx=tap_base+lane_idx;
 bank_idx=read_rotation-lane_idx;
 if(tap_idx<65 && tap_idx<=job_count)
 partial_sum=partial_sum+$signed(bank_data[bank_idx*16+:16])*$signed(coeff_mem[job_phase*65+tap_idx]);
 end
 total_sum=accumulator+partial_sum;
 abs_sum=total_sum<0?-total_sum:total_sum;
 rounded=(abs_sum+48'sd16384)>>>15;
 if(total_sum<0) rounded=-rounded;
 end
 always @(posedge clk) begin
 if(rst) begin
 seen<=0;head_ptr<=0;tail_ptr<=0;working<=0;out_valid<=0;
 for(reset_idx=0;reset_idx<CHANNELS;reset_idx=reset_idx+1) outstanding[reset_idx]<=0;
 job_channel<=0;job_frame<=0;job_pos<=0;job_count<=0;job_phase<=0;tap_base<=0;issue_base<=0;read_valid<=0;accumulator<=0;
 end else begin
 if(out_valid&&out_ready) out_valid<=0;
 if(accept) begin
 seen[channel_id]<=1;last_frame[channel_id]<=frame_index;
 write_pos[channel_id]<=pos_now+1'b1;
 history_count[channel_id]<=count_now<64?count_now+1'b1:count_now;
 if(tick_now<8) begin
 outstanding[channel_id]<=1;
 queue_channel[tail_ptr[QW-1:0]]<=channel_id;
 queue_frame[tail_ptr[QW-1:0]]<=frame_index;
 queue_pos[tail_ptr[QW-1:0]]<=pos_now;
 queue_count[tail_ptr[QW-1:0]]<=count_now;
 queue_phase[tail_ptr[QW-1:0]]<=tick_now[2:0];
 tail_ptr<=tail_ptr+1'b1;
 tick_state[channel_id]<=tick_now+5'd17;
 end else tick_state[channel_id]<=tick_now-5'd8;
 end
 if(!working && head_ptr!=tail_ptr && (!out_valid||out_ready)) begin
 job_channel<=queue_channel[head_ptr[QW-1:0]];
 job_frame<=queue_frame[head_ptr[QW-1:0]];
 job_pos<=queue_pos[head_ptr[QW-1:0]];
 job_count<=queue_count[head_ptr[QW-1:0]];
 job_phase<=queue_phase[head_ptr[QW-1:0]];
 head_ptr<=head_ptr+1'b1;
 working<=1;tap_base<=0;issue_base<=0;read_valid<=0;accumulator<=0;
 end else if(working) begin
 read_valid<=issue_base<=64;
 if(issue_base<=64) issue_base<=issue_base+4;
 if(read_valid) begin
 if(tap_base==64) begin
 outstanding[job_channel]<=0;
 working<=0;out_valid<=1;out_channel<=job_channel;out_frame<=job_frame;
 audio_out<=rounded>32767?16'sd32767:rounded< -32768?16'sh8000:rounded[15:0];
 end else begin accumulator<=total_sum;tap_base<=tap_base+4;end
 end
 end
 end
 end
endmodule
