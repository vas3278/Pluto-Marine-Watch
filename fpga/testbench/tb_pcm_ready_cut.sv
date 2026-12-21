`timescale 1ns/1ps
module tb_pcm_ready_cut;
 reg clk=0;
 always #5 clk=~clk;
 reg rst=1, in_valid=0, out_ready=0;
 reg [86:0] in_data=0;
 wire in_ready,out_valid;
 wire [86:0] out_data;
 reg [86:0] expected[0:4095];
 integer sent=0,seen=0,cycle,resets=0,stalls=0;
 reg [31:0] rng=32'h4a3471a9;
 pmw_iq_elastic #(.WIDTH(87)) dut(.*);
 task tick(input bit reset_i,input bit valid_i,input bit ready_i);
   bit ready_before;
   begin
     @(negedge clk);
     rst=reset_i;in_valid=valid_i;
     in_data={sent[6:0],32'haced0000,sent[31:0],~sent[15:0]};
     #1; ready_before=in_ready; out_ready=ready_i;
     #1;
     if(in_ready!==ready_before) $fatal(1,"downstream ready leaked upstream");
     if(rst) begin
       if(in_ready||out_valid) $fatal(1,"reset handshake");
       sent=0;seen=0;resets=resets+1;
     end else begin
       if(out_valid) begin
         if(seen>=sent||out_data!==expected[seen]) $fatal(1,"PCM beat mismatch at %0d",seen);
         if(out_ready) seen=seen+1;
       end
       if(in_valid&&in_ready) begin expected[sent]=in_data;sent=sent+1;end
       if(in_valid&&!in_ready) stalls=stalls+1;
     end
     @(posedge clk);
   end
 endtask
 initial begin
   tick(1,0,0);
   for(cycle=0;cycle<64;cycle=cycle+1) begin
     tick(0,1,1);
     if(sent!=cycle+1||seen!=cycle) $fatal(1,"steady-state throughput");
   end
   tick(0,1,0); // Full: synchronous reset must discard both entries.
   if(sent-seen!=2) $fatal(1,"did not fill");
   tick(1,1,1);
   for(cycle=0;cycle<3000;cycle=cycle+1) begin
     rng={rng[30:0],rng[31]^rng[21]^rng[1]^rng[0]};
     tick(0,rng[0]||rng[2],rng[3]||rng[7]);
   end
   repeat(3) tick(0,0,1);
   if(sent!=seen||stalls==0||resets!=2) $fatal(1,"incomplete exercise");
   $display("PASS PCM elastic: %0d random beats, %0d stalls, full-buffer reset and 64 cycles at one beat/cycle",seen,stalls);
   $finish;
 end
endmodule
