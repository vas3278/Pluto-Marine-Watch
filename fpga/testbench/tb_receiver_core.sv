// Full selected-channel receiver integration, both marine profiles.
module tb_receiver_core;
 parameter N=256;
 localparam W=$clog2(N),FRAMES=40,SAMPLES=16*N+39*(N/2);
 `include "marine_params.vh"
 `include "receiver_params.vh"
 reg clk=0;always #5 clk=~clk;
 reg rst=1,adc_valid=0,pcm_ready=1,digital_ready=1;
 reg [31:0] adc_iq;
 wire pcm_valid,metric_valid,digital_valid,rx_active,event_start,event_end,gap_detected,fault;
 wire [6:0] pcm_channel,metric_channel,digital_channel;
 wire [63:0] pcm_frame,metric_frame,digital_frame;
 wire signed [15:0] pcm_data;
 wire [57:0] block_power_sum,noise_power_sum;
 wire signed [23:0] digital_i,digital_q;
 pmw_receiver_core #(.N(N),.SHIFT(PHASE_SHIFT),.MASK(MARINE_MASK),.DIGITAL_MASK(TEST_DIGITAL_MASK),
 .COEFF_FILE("marine.mem"),.TWIDDLE_FILE("marine_twiddle.mem")) dut(.route_count(8'd0),.route_lookup_id(),.route_lookup_bin({$clog2(N){1'b0}}),.route_lookup_valid(1'b0),.route_lookup_digital(1'b0),.*);
 integer fi,fo,rc,ii,qq,ef,eb,ei,eq,acc,cycles,sent,pcm_count,digital_count;
 integer expected_id,scan_idx;
 reg [63:0] prior_pcm[0:MARINE_COUNT-1];
 reg [MARINE_COUNT-1:0] seen_pcm=0;
 always @(posedge clk) if(!rst) begin
 if(fault||gap_detected) $fatal(1,"receiver fault");
 if(digital_valid&&digital_ready) begin
 rc=$fscanf(fo,"%d %d %d %d",ef,eb,ei,eq);
 expected_id=0;
 for(scan_idx=0;scan_idx<eb;scan_idx=scan_idx+1) if(MARINE_MASK[scan_idx]) expected_id=expected_id+1;
 if(rc!=4||digital_frame!=ef||digital_channel!=expected_id||digital_i!==ei||digital_q!==eq)
 $fatal(1,"digital route mismatch");
 digital_count=digital_count+1;
 end
 if(pcm_valid&&pcm_ready) begin
 if(TEST_DIGITAL_IDS[pcm_channel]) $fatal(1,"digital channel leaked into PCM");
 if(seen_pcm[pcm_channel]&&pcm_frame<=prior_pcm[pcm_channel]) $fatal(1,"PCM timestamp");
 seen_pcm[pcm_channel]=1;prior_pcm[pcm_channel]=pcm_frame;
 pcm_count=pcm_count+1;
 end
 end
 initial begin
 fi=$fopen("stream_iq.txt","r");fo=$fopen("digital_expected.txt","r");
 if(!fi||!fo) $fatal(1,"missing vectors");
 acc=0;cycles=0;sent=0;pcm_count=0;digital_count=0;
 repeat(2) @(negedge clk);rst=0;
 while(sent<SAMPLES) begin
 adc_valid=0;acc=acc+N;
 if(acc>=4000) begin
 acc=acc-4000;rc=$fscanf(fi,"%d %d",ii,qq);
 if(rc!=2) $fatal(1,"input vectors");
 adc_valid=1;adc_iq={qq[15:0],ii[15:0]};sent=sent+1;
 end
 digital_ready=(cycles%5!=0);
 @(negedge clk);cycles=cycles+1;
 end
 adc_valid=0;digital_ready=1;
 repeat(4000) @(negedge clk);
 if(fault||digital_count!=FRAMES*TEST_DIGITAL_COUNT||pcm_count!=(MARINE_COUNT-TEST_DIGITAL_COUNT)*13)
 $fatal(1,"receiver totals PCM=%0d digital=%0d",pcm_count,digital_count);
 $display("PASS integrated receiver N=%0d PCM=%0d digital=%0d",N,pcm_count,digital_count);
 $finish;
 end
endmodule
