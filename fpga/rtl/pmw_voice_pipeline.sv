// Voice pipeline for dense channel IDs. Input is a fixed-rate source, not a
// ready/valid source. Sticky overrun reports a dropped audio sample.
// PCM and squelch metrics are independent streams; PCM is continuous for pre-roll.
module pmw_voice_pipeline #(
 parameter integer CHANNELS=93,IDW=7,HOP=256,
 parameter integer ENABLE_METRICS=1,BLOCK_SAMPLES=500,ATTACK_BLOCKS=3,HANG_BLOCKS=50,
 parameter [48:0] INITIAL_NOISE=49'd4096,
 parameter COEFF_FILE="audio.mem",
 parameter integer PIPELINED_AUDIO=0,FOLDED_FM=0
)(
 input wire clk,rst,in_valid,
 input wire [IDW-1:0] channel_id,
 input wire [63:0] frame_index,
 input wire signed [23:0] iq_i,iq_q,
 output wire pcm_valid,
 input wire pcm_ready,
 output wire [IDW-1:0] pcm_channel,
 output wire [63:0] pcm_frame,
 output wire signed [15:0] pcm_data,
 output wire metric_valid,
 output wire [IDW-1:0] metric_channel,
 output wire [63:0] metric_frame,
 output wire [57:0] block_power_sum,noise_power_sum,
 output wire rx_active,event_start,event_end,gap_detected,
 output reg overrun
);
 wire fm_valid,fm_phase_valid;
 wire [IDW-1:0] fm_channel;
 wire [63:0] fm_frame;
 wire [48:0] fm_power;
 wire signed [15:0] fm_audio;
 wire audio_ready, fm_overflow;
 wire admitted=in_valid&&(channel_id<CHANNELS);
 pmw_fm_demod #(.W(IDW),.N(CHANNELS),.HOP(HOP),.FOLDED_PHASE(FOLDED_FM),.POWER_OUTPUT(ENABLE_METRICS||!FOLDED_FM)) demod_inst(
 .clk(clk),.rst(rst),.valid(admitted),.bin(channel_id),.frame_index(frame_index),
 .iq_i(iq_i),.iq_q(iq_q),.out_valid(fm_valid),.out_phase_valid(fm_phase_valid),
 .out_bin(fm_channel),.out_frame(fm_frame),.out_power(fm_power),.audio(fm_audio),.overflow(fm_overflow));
 generate if(ENABLE_METRICS) begin: local_metrics
 pmw_power_squelch #(.W(IDW),.N(CHANNELS),.HOP(HOP),.BLOCK_SAMPLES(BLOCK_SAMPLES),
 .ATTACK_BLOCKS(ATTACK_BLOCKS),.HANG_BLOCKS(HANG_BLOCKS),.INITIAL_NOISE(INITIAL_NOISE)) squelch_inst(
 .clk(clk),.rst(rst),.valid(fm_valid),.bin(fm_channel),.frame_index(fm_frame),
 .sample_power(fm_power),.metric_valid(metric_valid),.metric_bin(metric_channel),
 .metric_frame(metric_frame),.block_power_sum(block_power_sum),.noise_power_sum(noise_power_sum),
 .active(rx_active),.event_start(event_start),.event_end(event_end),.gap_detected(gap_detected));
 end else begin: no_local_metrics
 assign metric_valid=0;assign metric_channel=0;assign metric_frame=0;
 assign block_power_sum=0;assign noise_power_sum=0;assign rx_active=0;
 assign event_start=0;assign event_end=0;assign gap_detected=0;
 end endgenerate
 generate if(PIPELINED_AUDIO) begin: pipelined_audio
 pmw_audio_fir_mac_pipelined #(.CHANNELS(CHANNELS),.W(IDW),.HOP(HOP),.DEPTH(128),.COEFF_FILE(COEFF_FILE)) audio_inst(
 .clk(clk),.rst(rst),.in_valid(fm_valid),.in_ready(audio_ready),
 .channel_id(fm_channel),.frame_index(fm_frame),.audio_in(fm_audio),
 .out_valid(pcm_valid),.out_ready(pcm_ready),.out_channel(pcm_channel),
 .out_frame(pcm_frame),.audio_out(pcm_data));
 end else begin: original_audio
 pmw_audio_fir_mac #(.CHANNELS(CHANNELS),.W(IDW),.HOP(HOP),.DEPTH(128),.COEFF_FILE(COEFF_FILE)) audio_inst(
 .clk(clk),.rst(rst),.in_valid(fm_valid),.in_ready(audio_ready),
 .channel_id(fm_channel),.frame_index(fm_frame),.audio_in(fm_audio),
 .out_valid(pcm_valid),.out_ready(pcm_ready),.out_channel(pcm_channel),
 .out_frame(pcm_frame),.audio_out(pcm_data));
 end endgenerate
 always @(posedge clk) begin
 if(rst) overrun<=0;
 else if(fm_overflow||(fm_valid&&!audio_ready)||(in_valid&&!admitted)) overrun<=1;
 end
endmodule
