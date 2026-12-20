// Board-independent receiver core. ADC CDC and DMA transport are external.
// Digital channels bypass all voice-only processing.
module pmw_receiver_core #(
 parameter integer N=512,SHIFT=8,IDW=7,CHANNELS=93,W=$clog2(N),
 parameter integer DYNAMIC_ROUTES=0,
 parameter [N-1:0] MASK={N{1'b0}},DIGITAL_MASK={N{1'b0}},
 parameter COEFF_FILE="fir.mem",TWIDDLE_FILE="twiddle.mem",AUDIO_FILE="audio.mem"
)(
 input wire clk,rst,adc_valid,
 input wire [31:0] adc_iq,
 input wire [7:0] route_count,
 output wire [6:0] route_lookup_id,
 input wire [$clog2(N)-1:0] route_lookup_bin,
 input wire route_lookup_valid,route_lookup_digital,
 input wire pcm_ready,digital_ready,
 output wire pcm_valid,metric_valid,digital_valid,
 output wire [IDW-1:0] pcm_channel,metric_channel,digital_channel,
 output wire [63:0] pcm_frame,metric_frame,digital_frame,
 output wire signed [15:0] pcm_data,
 output wire [57:0] block_power_sum,noise_power_sum,
 output wire rx_active,event_start,event_end,gap_detected,
 output wire signed [23:0] digital_i,digital_q,
 output wire fault
);
 wire bin_valid,bin_ready,selected,pfb_fault,voice_fault,pfb_done;
 wire [W-1:0] fft_bin;
 wire [IDW-1:0] dense_id;
 wire signed [23:0] sample_i,sample_q;
 wire [63:0] sample_frame;
 wire [6:0] dynamic_id;
 wire dynamic_digital;
 wire is_digital=DYNAMIC_ROUTES?dynamic_digital:DIGITAL_MASK[fft_bin];
 wire sample_accept=bin_valid&&selected&&bin_ready;
 reg power_valid;
 reg [IDW-1:0] power_channel;
 reg [63:0] power_frame;
 reg signed [47:0] power_i_sq,power_q_sq;
 generate if(DYNAMIC_ROUTES) begin: registered_power_operands
 // Split FFT read-bank/odd-frame selection from the DSP input. These data
 // and their metadata are captured on the exact same accepted route edge.
 (* keep="true" *) reg signed [23:0] power_operand_i,power_operand_q;
 reg operand_valid;
 reg [IDW-1:0] operand_channel;
 reg [63:0] operand_frame;
 always @(posedge clk) begin
   if(rst) begin operand_valid<=0;power_valid<=0;end
   else begin
     operand_valid<=sample_accept;
     power_valid<=operand_valid;
     if(sample_accept) begin
       power_operand_i<=sample_i;power_operand_q<=sample_q;
       operand_channel<=dense_id;operand_frame<=sample_frame;
     end
     if(operand_valid) begin
       power_channel<=operand_channel;power_frame<=operand_frame;
       power_i_sq<=power_operand_i*power_operand_i;
       power_q_sq<=power_operand_q*power_operand_q;
     end
   end
 end
 end else begin: direct_power_operands
 always @(posedge clk) begin
   if(rst) power_valid<=0;
   else begin
     power_valid<=sample_accept;
     if(sample_accept) begin
       power_channel<=dense_id;power_frame<=sample_frame;
       power_i_sq<=sample_i*sample_i;power_q_sq<=sample_q*sample_q;
     end
   end
 end
 end endgenerate
 wire [48:0] route_power={1'b0,power_i_sq}+{1'b0,power_q_sq};
 wire metrics_fault;
 generate if(DYNAMIC_ROUTES) begin: pipelined_metrics
 pmw_power_squelch_pipelined #(.W(IDW),.N(CHANNELS),.HOP(N/2)) shared_metrics(
 .clk(clk),.rst(rst),.valid(power_valid),.bin(power_channel),.frame_index(power_frame),
 .sample_power(route_power),.metric_valid(metric_valid),.metric_bin(metric_channel),
 .metric_frame(metric_frame),.block_power_sum(block_power_sum),.noise_power_sum(noise_power_sum),
 .active(rx_active),.event_start(event_start),.event_end(event_end),.gap_detected(gap_detected),.sequence_fault(metrics_fault));
 end else begin: immediate_metrics
 assign metrics_fault=0;
 pmw_power_squelch #(.W(IDW),.N(CHANNELS),.HOP(N/2)) shared_metrics(
 .clk(clk),.rst(rst),.valid(power_valid),.bin(power_channel),.frame_index(power_frame),
 .sample_power(route_power),.metric_valid(metric_valid),.metric_bin(metric_channel),
 .metric_frame(metric_frame),.block_power_sum(block_power_sum),.noise_power_sum(noise_power_sum),
 .active(rx_active),.event_start(event_start),.event_end(event_end),.gap_detected(gap_detected));
 end endgenerate
 assign bin_ready=!is_digital||digital_ready;
 assign digital_valid=bin_valid&&selected&&is_digital;
 assign digital_channel=dense_id;
 assign digital_frame=sample_frame;
 assign digital_i=sample_i;
 assign digital_q=sample_q;
 assign fault=pfb_fault||voice_fault||metrics_fault;
 pmw_channelizer_stream #(.N(N),.SHIFT(SHIFT),.MASK(MASK),.DYNAMIC_ROUTES(DYNAMIC_ROUTES),.ROUTE_CAPACITY(CHANNELS),
 .COEFF_FILE(COEFF_FILE),.TWIDDLE_FILE(TWIDDLE_FILE)) core_inst(
 .clk(clk),.rst(rst),.write_valid(adc_valid),.write_iq(adc_iq),.ready(bin_ready),
 .valid(bin_valid),.bin(fft_bin),.out_i(sample_i),.out_q(sample_q),
 .output_frame(sample_frame),.done(pfb_done),.error(pfb_fault),
 .route_count(route_count),.route_lookup_id(route_lookup_id),.route_lookup_bin(route_lookup_bin),
 .route_lookup_valid(route_lookup_valid),.route_lookup_digital(route_lookup_digital),.output_route_id(dynamic_id),.output_route_digital(dynamic_digital));
 generate if(DYNAMIC_ROUTES) begin: runtime_map
   assign selected=bin_valid;
   assign dense_id=dynamic_id;
 end else begin: static_map
   pmw_channel_index #(.N(N),.IDW(IDW),.MASK(MASK)) map_inst(
     .fft_bin(fft_bin),.selected(selected),.channel_id(dense_id));
 end endgenerate
 pmw_voice_pipeline #(.PIPELINED_AUDIO(DYNAMIC_ROUTES),.FOLDED_FM(DYNAMIC_ROUTES),.CHANNELS(CHANNELS),.IDW(IDW),.HOP(N/2),.COEFF_FILE(AUDIO_FILE),.ENABLE_METRICS(0)) voice_inst(
 .clk(clk),.rst(rst),.in_valid(bin_valid&&selected&&!is_digital),
 .channel_id(dense_id),.frame_index(sample_frame),.iq_i(sample_i),.iq_q(sample_q),
 .pcm_valid(pcm_valid),.pcm_ready(pcm_ready),.pcm_channel(pcm_channel),
 .pcm_frame(pcm_frame),.pcm_data(pcm_data),.metric_valid(),
 .metric_channel(),.metric_frame(),.block_power_sum(),.noise_power_sum(),
 .rx_active(),.event_start(),.event_end(),.gap_detected(),.overrun(voice_fault));
endmodule
