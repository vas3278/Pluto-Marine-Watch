module tb_fm_gain_pipeline;
 reg clk=0; always #5 clk=~clk;
 reg rst=1;
 reg inject_valid=0,inject_good=0;
 reg [5:0] inject_bin;
 reg [63:0] inject_frame;
 reg [48:0] inject_power;
 reg signed [23:0] inject_phase;
 wire out_valid,out_phase_valid,overflow;
 wire [5:0] out_bin;
 wire [63:0] out_frame;
 wire [48:0] out_power;
 wire signed [15:0] audio;
 pmw_fm_demod #(.W(6),.N(36),.HOP(512),.FOLDED_PHASE(1)) dut(
 .clk(clk),.rst(rst),.valid(1'b0),.bin(6'd0),.frame_index(64'd0),
 .iq_i(24'sd0),.iq_q(24'sd0),.out_valid(out_valid),.out_phase_valid(out_phase_valid),
 .out_bin(out_bin),.out_frame(out_frame),.out_power(out_power),.audio(audio),.overflow(overflow));
 integer idx,slot,expect_audio[0:2];
 reg expect_valid[0:2],expect_good[0:2];
 reg [118:0] expect_tags[0:2];
 integer checked=0;
 function automatic integer model(input integer ph);
 integer prod,magn;
 begin
 prod=ph*5;
 magn=( (prod<0?-prod:prod)+64 )/128;
 model=prod<0?-magn:magn;
 if(model>32767) model=32767;
 if(model< -32768) model=-32768;
 end
 endfunction
 always @(posedge clk) begin
   if(rst) for(slot=0;slot<3;slot=slot+1) begin
     expect_valid[slot]=0;expect_good[slot]=0;expect_audio[slot]=0;
   end else begin
     for(slot=2;slot>0;slot=slot-1) begin
       expect_valid[slot]=expect_valid[slot-1];expect_good[slot]=expect_good[slot-1];
       expect_tags[slot]=expect_tags[slot-1];expect_audio[slot]=expect_audio[slot-1];
     end
     expect_valid[0]=inject_valid;expect_good[0]=inject_valid&&inject_good;
     expect_tags[0]={inject_bin,inject_frame,inject_power};
     expect_audio[0]=expect_good[0]?model(int'(inject_phase)):0;
   end
   #1;
   if(out_valid!==expect_valid[2]||out_phase_valid!==expect_good[2]||
      int'($signed(audio))!==expect_audio[2]||overflow!==0)
     $fatal(1,"gain mismatch idx=%0d audio=%0d expected=%0d",idx,audio,expect_audio[2]);
   if(out_valid) begin
     if({out_bin,out_frame,out_power}!==expect_tags[2]) $fatal(1,"gain sideband mismatch");
     checked=checked+1;
   end
 end
 initial begin
 force dut.phase=inject_phase;
 force dut.folded_phase.phase_sample_valid=inject_valid;
 force dut.folded_phase.phase_good=inject_good;
 force dut.folded_phase.phase_bin=inject_bin;
 force dut.folded_phase.phase_frame=inject_frame;
 force dut.folded_phase.phase_power=inject_power;
 repeat(2) @(negedge clk);
 for(idx=0;idx<2010;idx=idx+1) begin
   rst=(idx==103||idx==1131);
   inject_valid=idx<2000&&idx%13!=0;inject_good=idx%7!=0;
   inject_bin=idx%36;inject_frame=64'hfedcba9800000000+idx;
   inject_power=49'h123456789abcd-idx;
   case(idx%11)
     0:inject_phase=24'sh800000;
     1:inject_phase=24'sh7fffff;
     2:inject_phase=64+128*(idx%100);
     3:inject_phase=-64-128*(idx%100);
     4:inject_phase=838835+(idx%97);
     5:inject_phase=-838835-(idx%97);
     6:inject_phase=0;
     default:inject_phase=$random;
   endcase
   @(negedge clk);
 end
 if(checked<1800) $fatal(1,"insufficient gain coverage");
 $display("PASS folded FM gain bit-exact and fixed-latency sidebands, %0d samples",checked);
 $finish;
 end
endmodule
