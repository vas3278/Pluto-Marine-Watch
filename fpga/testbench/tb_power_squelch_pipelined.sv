`timescale 1ns/1ps
module tb_power_squelch_pipelined;
 localparam integer N=36,W=6,LATENCY=6;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,valid=0;
 reg [W-1:0] bin=0;
 reg [63:0] frame_index=0;
 reg [48:0] sample_power=0;
 wire mv_legacy,gap_legacy,st_legacy,en_legacy,act_legacy;
 wire mv_new,gap_new,st_new,en_new,act_new,sequence_fault;
 wire [W-1:0] route_legacy,route_new;
 wire [63:0] frame_legacy,frame_new;
 wire [57:0] power_legacy,power_new,noise_legacy,noise_new;
 pmw_power_squelch #(.N(N),.W(W),.HOP(256),.BLOCK_SAMPLES(4),.ATTACK_BLOCKS(2),.HANG_BLOCKS(3)) legacy(
   .clk(clk),.rst(rst),.valid(valid),.bin(bin),.frame_index(frame_index),.sample_power(sample_power),
   .metric_valid(mv_legacy),.metric_bin(route_legacy),.metric_frame(frame_legacy),
   .block_power_sum(power_legacy),.noise_power_sum(noise_legacy),.active(act_legacy),
   .event_start(st_legacy),.event_end(en_legacy),.gap_detected(gap_legacy));
 pmw_power_squelch_pipelined #(.N(N),.W(W),.HOP(256),.BLOCK_SAMPLES(4),.ATTACK_BLOCKS(2),.HANG_BLOCKS(3)) redesigned(
   .clk(clk),.rst(rst),.valid(valid),.bin(bin),.frame_index(frame_index),.sample_power(sample_power),
   .metric_valid(mv_new),.metric_bin(route_new),.metric_frame(frame_new),
   .block_power_sum(power_new),.noise_power_sum(noise_new),.active(act_new),
   .event_start(st_new),.event_end(en_new),.gap_detected(gap_new),.sequence_fault(sequence_fault));
 localparam integer RECORD_W=5+W+64+116;
 reg [RECORD_W-1:0] reference_pipe[0:LATENCY];
 integer delay_pos, compared=0, starts=0, stops=0, gaps=0;
 reg compare_en=1;
 always @(posedge clk) begin
   #1;
   if(rst) begin
     for(delay_pos=0;delay_pos<=LATENCY;delay_pos=delay_pos+1) reference_pipe[delay_pos]=0;
   end else if(compare_en) begin
     for(delay_pos=LATENCY;delay_pos>0;delay_pos=delay_pos-1) reference_pipe[delay_pos]=reference_pipe[delay_pos-1];
     reference_pipe[0]={mv_legacy,gap_legacy,st_legacy,en_legacy,
       (mv_legacy||gap_legacy) ? {act_legacy,route_legacy,frame_legacy} : {(1+W+64){1'b0}},
       mv_legacy ? {power_legacy,noise_legacy} : 116'd0};
     if({mv_new,gap_new,st_new,en_new,
       (mv_new||gap_new) ? {act_new,route_new,frame_new} : {(1+W+64){1'b0}},
       mv_new ? {power_new,noise_new} : 116'd0} !== reference_pipe[LATENCY] || sequence_fault)
       $fatal(1,"squelch mismatch at %0t: flags %b vs %b", $time,{mv_new,gap_new,st_new,en_new},reference_pipe[LATENCY][RECORD_W-1-:4]);
     compared=compared+mv_new; starts=starts+st_new; stops=stops+en_new; gaps=gaps+gap_new;
   end
 end
 integer frame_no,route_no;
 initial begin
   repeat(4) @(negedge clk);rst=0;
   for(frame_no=0;frame_no<85;frame_no=frame_no+1) begin
     // consecutive routes, silence, high/low noise adjustment, open/hang/gaps, max-value power
     for(route_no=0;route_no<N;route_no=route_no+1) begin
       @(negedge clk);
       valid=!(frame_no==44&&route_no<17);
       bin=route_no;frame_index=64'hffff_ffff_ffff_d000+frame_no*256;
       if(frame_no<8) sample_power=4096-(route_no*17);
       else if(frame_no<20) sample_power=80000+route_no;
       else if(frame_no<40) sample_power=route_no+23;
       else if(frame_no>=68&&frame_no<72) sample_power={49{1'b1}};
       else sample_power=($unsigned(frame_no*127+route_no*41))%12341;
     end
     @(negedge clk);valid=0;
     if(frame_no==55) begin
       // Flush partially-filled stages and state at an epoch reset.
       rst=1;repeat(2) @(negedge clk);rst=0;
     end
   end
   repeat(LATENCY+2) @(negedge clk);
   if(compared<650||starts<36||stops<36||gaps!=17) $fatal(1,"missing test coverage");
   compare_en=0;valid=1;bin=0;
   repeat(2) @(negedge clk);
   if(!sequence_fault) $fatal(1,"repeated in-flight route was not flagged");
   $display("PASS Standard squelch: %0d exact metrics, %0d starts, %0d stops, %0d gaps; reset and scheduler fault",compared,starts,stops,gaps);
   $finish;
 end
endmodule
