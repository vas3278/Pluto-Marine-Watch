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
   $display("PASS epoch reset CDC");$finish;
 end
 initial begin #5000;$fatal(1,"timeout");end
endmodule
