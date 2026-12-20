
module tb_fm_phase_folded;
 localparam W=6, BURST=36, PERIOD=2000, FRAMES=4;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,valid=0,phase_valid=0;
 reg [W-1:0] bin=0;
 reg [63:0] frame_index=0;
 reg signed [48:0] dot=0,cross_product=0;
 reg [48:0] power=0;
 wire out_valid,out_phase_valid,overflow;
 wire [W-1:0] out_bin,ref_bin;
 wire [63:0] out_frame,ref_frame;
 wire [48:0] out_power,ref_power;
 wire signed [23:0] phase,ref_phase;
 wire ref_valid,ref_good;
 pmw_fm_phase_folded #(.W(W)) dut(.*);
 pmw_fm_phase #(.W(W)) reference(.clk(clk),.rst(rst),.valid(valid),.phase_valid(phase_valid),
 .bin(bin),.frame_index(frame_index),.dot(dot),.cross_product(cross_product),.power(power),
 .out_valid(ref_valid),.out_phase_valid(ref_good),.out_bin(ref_bin),.out_frame(ref_frame),
 .phase(ref_phase),.out_power(ref_power));
 wire audio_ready,pcm_valid;
 wire [W-1:0] pcm_bin;
 wire [63:0] pcm_frame;
 wire signed [15:0] pcm;
 pmw_audio_fir_mac_pipelined #(.CHANNELS(36),.W(W),.HOP(256)) audio_stage(
 .clk(clk),.rst(rst),.in_valid(out_valid),.in_ready(audio_ready),.channel_id(out_bin),
 .frame_index(out_frame),.audio_in(phase[15:0]),.out_valid(pcm_valid),.out_ready(1'b1),
 .out_channel(pcm_bin),.out_frame(pcm_frame),.audio_out(pcm));
 reg [W+137:0] expected[0:FRAMES*BURST-1];
 integer got=0,queued=0,clocks=0,worst=0,elapsed,f,k,pcm_count=0,pcm_last=0;
 integer launched[0:FRAMES-1];
 always @(posedge clk) if(!rst) begin
 clocks=clocks+1;
 if(overflow|| (out_valid&&!audio_ready)) $fatal(1,"lost FM/audio input");
 if(pcm_valid) begin
 if(pcm_bin!=pcm_count%BURST || pcm_frame!=(pcm_count<BURST?0:768))
 $fatal(1,"audio chronology");
 pcm_count=pcm_count+1;pcm_last=clocks;
 if(pcm_count%BURST==0 && clocks-launched[pcm_frame==0?0:3]>=PERIOD)
 $fatal(1,"audio meets no frame budget");
 end
 if(ref_valid) begin
 expected[queued]={ref_good,ref_bin,ref_frame,ref_power,ref_phase};queued=queued+1;
 end
 if(out_valid) begin
 if(got>=queued||{out_phase_valid,out_bin,out_frame,out_power,phase}!==expected[got])
 $fatal(1,"folded FM differs at %0d",got);
 if(got%BURST==BURST-1) begin
 elapsed=clocks-launched[got/BURST];
 if(elapsed>worst) worst=elapsed;
 if(elapsed+27>=PERIOD) $fatal(1,"FM plus final audio job missed frame");
 end
 got=got+1;
 end
 end
 initial begin
 repeat(3) @(negedge clk);rst=0;
 for(f=0;f<FRAMES;f=f+1) begin
 launched[f]=clocks;
 for(k=0;k<BURST;k=k+1) begin
 bin=k;frame_index=f*256;valid=1;phase_valid=k%7!=0;
 dot={$random,$random};cross_product={$random,$random};power={$random,$random};
 case(k)
 1:begin dot=0;cross_product=0;end
 2:begin dot=49'sh1000000000000;cross_product=0;end
 3:begin dot=0;cross_product=49'sh1000000000000;end
 4:begin dot=49'sh0ffffffffffff;cross_product=49'sh0ffffffffffff;end
 endcase
 @(negedge clk);
 end
 valid=0;
 repeat(PERIOD-BURST) @(negedge clk);
 end
 if(got!=FRAMES*BURST||queued!=got||overflow||pcm_count!=2*BURST) $fatal(1,"FM counts");
 $display("PASS folded FM: %0d bit-exact samples, worst %0d clocks per burst, with observed last PCM %0d",got,worst,pcm_last-launched[3]);
 $finish;
 end
endmodule
