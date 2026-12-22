`timescale 1ns/1ps
module tb_epoch_reset_cdc;
 reg clk=0,adc_clk=0,adc_clock_on=0,reset_request=0;
 wire reset_ready,adc_enable;
 always #5 clk=~clk;
 always #17 if(adc_clock_on) adc_clk=~adc_clk;
 pmw_epoch_reset_cdc dut(.*);
 initial begin
   #2;reset_request=1;
   repeat(25) @(negedge clk);
   if(reset_ready || adc_enable) $fatal(1,"ack without ADC clock");
   adc_clock_on=1;
   repeat(30) @(negedge clk);
   if(!reset_ready || adc_enable) $fatal(1,"reset ack missing");
   reset_request=0;
   #1;if(reset_ready) $fatal(1,"stale ack");
   repeat(10) @(negedge clk);
   if(!adc_enable) $fatal(1,"enable missing");
   adc_clock_on=0;
   reset_request=1;
   repeat(25) @(negedge clk);
   if(reset_ready || adc_enable) $fatal(1,"stale second epoch ack");
   adc_clock_on=1;
   repeat(30) @(negedge clk);
   if(!reset_ready) $fatal(1,"second reset missing");
   // Complete a start-stop round trip on the core clock while the ADC
   // remains stopped and never sees reset release. Its old ACK cannot pass.
   adc_clock_on=0;
   @(negedge clk);reset_request=0;
   @(negedge clk);reset_request=1;
   repeat(17) @(negedge clk);
   if(reset_ready||adc_enable) $fatal(1,"old ACK reused without ADC release edges");
   #3;adc_clock_on=1;
   repeat(5) begin
     @(posedge adc_clk);#1;
     if(reset_ready) $fatal(1,"ACK before the full ADC hold");
   end
   repeat(20) @(negedge clk);
   if(!reset_ready||adc_enable) $fatal(1,"fresh ADC ACK missing");
   $display("PASS epoch reset CDC");$finish;
 end
 initial begin #5000;$fatal(1,"timeout");end
endmodule
