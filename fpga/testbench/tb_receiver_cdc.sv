// Wrapper-level ADC continuity and external fault propagation.
// Small test FIFO and accelerated ADC clock intentionally create overload.
module tb_receiver_cdc;
 reg epoch_reset=0,adc_clk=0,clk=0,adc_enable=0,adc_valid=0,m_axis_tready=1;
 reg [31:0] adc_iq=0;
 integer adc_half=39;
 always begin #(adc_half) adc_clk=~adc_clk;end
 always #5 clk=~clk;
 wire adc_armed,adc_full,adc_overflow,fault;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 wire m_axis_tvalid,m_axis_tlast;
 pmw_receiver_cdc #(.N(256),.SHIFT(0),.CHANNELS(4),.IQ_CHANNELS(1),.FIFO_AW(2),
 .MASK(256'hf),.DIGITAL_MASK(256'h8),.DIGITAL_IDS(4'h8),
 .COEFF_FILE("channelizer.mem"),.TWIDDLE_FILE("twiddle.mem")) dut(.route_count(8'd0),.route_lookup_id(),.route_lookup_bin(8'd0),.route_lookup_valid(1'b0),.route_lookup_digital(1'b0),.*);
 integer delivered=0,sent=0;
 reg check_order=0;
 always @(posedge clk) if(check_order&&dut.core_valid&&!fault&&!dut.rst) begin
   if(dut.core_iq!==32'h12340000+delivered) $fatal(1,"CDC receiver order");
   delivered=delivered+1;
 end
 task new_epoch;
 begin
   @(negedge adc_clk);epoch_reset=1;adc_valid=0;adc_enable=0;check_order=0;
   repeat(6) @(negedge adc_clk);
   epoch_reset=0;
   repeat(6) @(negedge adc_clk);
   if(fault||adc_overflow||adc_armed) $fatal(1,"epoch did not reset");
   sent=0;delivered=0;adc_enable=1;
   wait(adc_armed);check_order=1;
 end
 endtask
 task send_samples(input integer total);
 integer j;
 begin
   for(j=0;j<total;j=j+1) begin
     @(negedge adc_clk);adc_valid=1;adc_iq=32'h12340000+sent;
     sent=sent+1;
   end
   @(negedge adc_clk);adc_valid=0;
 end
 endtask
 initial begin
   new_epoch;
   send_samples(512);
   wait(delivered==sent);
   if(fault) $fatal(1,"unexpected wrapper fault");
   check_order=0;adc_half=1;
   send_samples(100);
   wait(fault);
   repeat(20) @(negedge clk);
   if(!adc_overflow||!dut.receiver_inst.page_inst.sticky_fault||adc_armed)
     $fatal(1,"ADC fault missing at receiver/page boundary");
   if(dut.core_valid) $fatal(1,"data after fault");
   adc_half=39;
   new_epoch;
   send_samples(256);
   wait(delivered==sent);
   if(fault||adc_overflow) $fatal(1,"restart failed");
   $display("PASS receiver CDC wrapper order, sticky DMA fault and epoch restart");
   $finish;
 end
 initial begin #2000000;$fatal(1,"wrapper timeout");end
endmodule
