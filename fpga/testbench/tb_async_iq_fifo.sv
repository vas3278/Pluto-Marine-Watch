module tb_async_iq_fifo;
 reg epoch_reset=1,adc_clk=0,core_clk=0;
 always #39 adc_clk=~adc_clk;
 initial begin #3; forever #5 core_clk=~core_clk; end
 reg adc_enable=0,adc_valid=0,core_ready=0;
 reg [31:0] adc_iq=0;
 wire adc_full,adc_armed,adc_overflow,core_fault,core_valid;
 wire [31:0] core_iq;
 wire shared_adc_reset=1'b0;
 wire adc_reset_local;
 pmw_async_iq_fifo #(.ADDR_W(4)) dut(.*);
 integer sent=0,received=0,ticks=0;
 reg checking=1,stall=0;
 reg [31:0] held;
 reg was_stalled=0;
 always @(posedge core_clk) begin
   if(epoch_reset || !checking) was_stalled=0;
   else begin
     if(was_stalled && (!core_valid || core_iq!==held)) $fatal(1,"FIFO unstable");
     if(core_valid && core_ready) begin
       if(core_iq!==32'h8a000000+received) $fatal(1,"FIFO order %0d %h",received,core_iq);
       received=received+1;
     end
     was_stalled=core_valid&&!core_ready; held=core_iq;
   end
 end
 always @(negedge core_clk) begin
   ticks=ticks+1;
   core_ready=!epoch_reset && !stall && ticks%97<72;
 end
 task send_words(input integer count);
   integer j;
   begin
     for(j=0;j<count;j=j+1) begin
       @(negedge adc_clk);
       adc_valid=1;adc_iq=32'h8a000000+sent;
       @(posedge adc_clk);
       if(checking && (!adc_armed || adc_full)) $fatal(1,"unexpected input loss");
       sent=sent+1;
       if(j%9==0) begin @(negedge adc_clk);adc_valid=0;end
     end
     @(negedge adc_clk);adc_valid=0;
   end
 endtask
 task reset_epoch;
   begin
     @(negedge adc_clk);epoch_reset=1;adc_enable=0;adc_valid=0;
     repeat(4) @(negedge adc_clk);
     sent=0;received=0;checking=1;stall=0;
     epoch_reset=0;
     repeat(6) @(negedge adc_clk);
     adc_enable=1;
     wait(adc_armed);
   end
 endtask
 initial begin
   reset_epoch;
   // Thousands of wraps; unrelated clock phases and independent pauses.
   send_words(4096);
   wait(received==sent);
   repeat(10) @(negedge core_clk);
   if(core_valid || adc_overflow || core_fault) $fatal(1,"clean epoch failed");
   // Deliberate overflow, sticky until common epoch reset.
   checking=0;stall=1;
   send_words(40);
   wait(core_fault);
   if(!adc_overflow || adc_armed) $fatal(1,"overflow not latched");
   repeat(8) @(negedge core_clk);
   if(core_valid) $fatal(1,"fault did not suppress data");
   reset_epoch;
   send_words(128);
   wait(received==sent);
   if(core_fault || adc_overflow) $fatal(1,"reset failed");
   // Reset while queued data exists, must discard prior epoch.
   stall=1;send_words(8);
   reset_epoch;
   send_words(512);
   wait(received==sent);
   repeat(10) @(negedge core_clk);
   if(core_valid || core_fault) $fatal(1,"stale data after reset");
   $display("PASS asynchronous IQ FIFO: order, wraps, stalls, overflow, epoch reset");
   $finish;
 end
 initial begin #3000000; $fatal(1,"FIFO timeout"); end
endmodule
