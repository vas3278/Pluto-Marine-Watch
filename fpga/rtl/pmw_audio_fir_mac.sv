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

// Four-lane audio resampler. Input history is circular; output jobs are queued.
// Channel IDs must be dense, unique, and in [0,CHANNELS).
module pmw_audio_fir_mac_pipelined #(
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
 // Preserve the original 64-bit modular comparison, but move the
 // constant add off the contiguity-to-history write control path.
 localparam [63:0] HOP_UNSIGNED=HOP;
 reg [63:0] expected_frame[0:CHANNELS-1];
 reg [4:0] tick_state[0:CHANNELS-1];
 reg [6:0] history_count[0:CHANNELS-1];
 reg [6:0] write_pos[0:CHANNELS-1];
 // 128 entries per channel allow queued jobs to survive subsequent writes.
 // One 64-bit group per cycle; lane zero is the least-significant word.
 // The canonical 8x65 coefficient file and its profile identity stay intact.
 (* rom_style="block" *) reg [63:0] coefficient_groups[0:255];
 reg [63:0] coefficient_read;
 // Canonical board and standalone builds read the packed file directly.
 // Custom scalar COEFF_FILE values retain their original file format.
 generate if(COEFF_FILE=="audio.mem") begin: canonical_coefficients
   initial $readmemh("audio_groups.mem",coefficient_groups);
 end else begin: custom_coefficients
 initial begin: pack_coefficients
   reg [15:0] scalar_coefficients[0:519];
   integer phase_idx, group_idx, word_idx;
   $readmemh(COEFF_FILE,scalar_coefficients);
   for(phase_idx=0;phase_idx<8;phase_idx=phase_idx+1)
     for(group_idx=0;group_idx<32;group_idx=group_idx+1)
       for(word_idx=0;word_idx<4;word_idx=word_idx+1)
         if(4*group_idx+word_idx<65)
           coefficient_groups[32*phase_idx+group_idx][16*word_idx+:16]=
               scalar_coefficients[65*phase_idx+4*group_idx+word_idx];
         else
           coefficient_groups[32*phase_idx+group_idx][16*word_idx+:16]=16'd0;
 end
 end endgenerate
 // One synchronous read on the original pop edge. Payload is never
 // consumed after reset until a fresh pop, so the BRAM latch needs no reset.
 localparam integer JOB_W=W+81;
 (* ram_style="block" *) reg [JOB_W-1:0] job_queue[0:DEPTH-1];
 reg [JOB_W-1:0] job_payload;
 reg [QW:0] head_ptr,tail_ptr;
 wire contiguous=seen[channel_id]&&(frame_index==expected_frame[channel_id]);
 wire [4:0] tick_now=contiguous?tick_state[channel_id]:0;
 wire [6:0] pos_now=seen[channel_id]?write_pos[channel_id]:0;
 wire [6:0] count_now=contiguous?history_count[channel_id]:0;
 wire queue_full=(tail_ptr-head_ptr)==DEPTH;
 // At most one outstanding convolution per channel; prevents history overwrite
 // under arbitrary downstream backpressure (including a discontinuity).
 assign in_ready=channel_id<CHANNELS && (outstanding[channel_id]==0) && (!queue_full||tick_now>=8);
 wire accept=in_valid&&in_ready;
 reg working;
 wire [W-1:0] job_channel;
 wire [63:0] job_frame;
 wire [6:0] job_pos,job_count;
 wire [2:0] job_phase;
 reg [6:0] tap_base;
 assign {job_channel,job_frame,job_pos,job_count,job_phase}=job_payload;
 wire pop_job=!working && head_ptr!=tail_ptr && (!out_valid||out_ready);
 // Simultaneous reads and writes have different addresses: empty cannot
 // pop, and full cannot enqueue (non-job samples may still be accepted).
 always @(posedge clk) begin
   if(!rst&&accept&&tick_now<8)
     job_queue[tail_ptr[QW-1:0]]<={channel_id,frame_index,pos_now,count_now,tick_now[2:0]};
   if(!rst&&pop_job) job_payload<=job_queue[head_ptr[QW-1:0]];
 end
 reg signed [47:0] accumulator;
 reg operand_valid,product_valid,pair_valid,sum_valid,finish_valid,abs_valid,round_valid,sign_valid;
 reg read_last,operand_last,product_last,pair_last,sum_last,negative;
 reg signed [15:0] history_operand[0:3], coefficient_operand[0:3];
 reg signed [31:0] product[0:3];
 reg signed [32:0] pair_lo,pair_hi;
 reg signed [33:0] lane_sum;
 reg signed [47:0] final_sum,absolute_sum,rounded,signed_rounded;
 reg round_negative;
 wire signed [47:0] total_sum=accumulator+{{14{lane_sum[33]}},lane_sum};
 wire signed [47:0] final_abs=final_sum[47]?-final_sum:final_sum;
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
 begin
   read_rotation<=issue_pos[1:0];
   coefficient_read<=coefficient_groups[{job_phase,issue_base[6:2]}];
 end
 // The issue tag travels with the synchronous bank data through every stage.
 // One group per cycle; the feedback path is a single 48-bit addition.
 genvar l;
 generate for(l=0;l<4;l=l+1) begin: lane
 localparam [1:0] LANE=l;
 wire [1:0] bank_idx=read_rotation-LANE;
 wire [7:0] tap={1'b0,tap_base}+l;
 wire tap_present=tap<65 && tap<=job_count;
 always @(posedge clk) begin
 if(read_valid) begin
 // An unfilled delay tap is undefined even when its coefficient is zero.
 history_operand[l]<=tap_present?$signed(bank_data[bank_idx*16+:16]):16'sd0;
 coefficient_operand[l]<=tap_present?coefficient_read[l*16+:16]:16'sd0;
 end
 if(operand_valid) product[l]<=history_operand[l]*coefficient_operand[l];
 end
 end endgenerate
 always @(posedge clk) begin
 if(rst) begin
 seen<=0;head_ptr<=0;tail_ptr<=0;working<=0;out_valid<=0;
 for(reset_idx=0;reset_idx<CHANNELS;reset_idx=reset_idx+1) outstanding[reset_idx]<=0;
 tap_base<=0;issue_base<=0;read_valid<=0;accumulator<=0;
 operand_valid<=0;product_valid<=0;pair_valid<=0;sum_valid<=0;finish_valid<=0;abs_valid<=0;round_valid<=0;sign_valid<=0;
 end else begin
 if(out_valid&&out_ready) out_valid<=0;
 if(accept) begin
 seen[channel_id]<=1;expected_frame[channel_id]<=frame_index+HOP_UNSIGNED;
 write_pos[channel_id]<=pos_now+1'b1;
 history_count[channel_id]<=count_now<64?count_now+1'b1:count_now;
 if(tick_now<8) begin
 outstanding[channel_id]<=1;
 tail_ptr<=tail_ptr+1'b1;
 tick_state[channel_id]<=tick_now+5'd17;
 end else tick_state[channel_id]<=tick_now-5'd8;
 end
 if(pop_job) begin
 head_ptr<=head_ptr+1'b1;
 working<=1;issue_base<=0;accumulator<=0;
 end
 read_valid<=working && issue_base<=64;
 if(working && issue_base<=64) begin
 tap_base<=issue_base; read_last<=issue_base==64; issue_base<=issue_base+4;
 end
 operand_valid<=read_valid; operand_last<=read_last;
 product_valid<=operand_valid; product_last<=operand_last;
 pair_valid<=product_valid; pair_last<=product_last;
 if(product_valid) begin
 pair_lo<=$signed({product[0][31],product[0]})+$signed({product[1][31],product[1]});
 pair_hi<=$signed({product[2][31],product[2]})+$signed({product[3][31],product[3]});
 end
 sum_valid<=pair_valid; sum_last<=pair_last;
 if(pair_valid) lane_sum<=$signed({pair_lo[32],pair_lo})+$signed({pair_hi[32],pair_hi});
 finish_valid<=sum_valid && sum_last;
 if(sum_valid) begin
 accumulator<=total_sum;
 if(sum_last) final_sum<=total_sum;
 end
 abs_valid<=finish_valid;
 if(finish_valid) begin
 negative<=final_sum[47];
 absolute_sum<=final_abs;
 end
 round_valid<=abs_valid;
 if(abs_valid) begin
 rounded<=(absolute_sum+48'sd16384)>>>15;
 round_negative<=negative;
 end
 sign_valid<=round_valid;
 if(round_valid) signed_rounded<=round_negative?-rounded:rounded;
 if(sign_valid) begin
 outstanding[job_channel]<=0;
 working<=0;out_valid<=1;out_channel<=job_channel;out_frame<=job_frame;
 audio_out<=signed_rounded>32767?16'sd32767:signed_rounded< -32768?16'sh8000:signed_rounded[15:0];
 end
 end
 end
endmodule
