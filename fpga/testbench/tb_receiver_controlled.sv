`timescale 1ns/1ps
module tb_receiver_controlled;
 reg clk=0; always #5 clk=~clk;
 reg rst=1;
 reg [4:0] s_axi_awaddr=0,s_axi_araddr=0;
 reg s_axi_awvalid=0,s_axi_wvalid=0,s_axi_bready=0,s_axi_arvalid=0,s_axi_rready=0;
 reg [31:0] s_axi_wdata=0;
 reg [3:0] s_axi_wstrb=0;
 wire s_axi_awready,s_axi_wready,s_axi_bvalid,s_axi_arready,s_axi_rvalid;
 wire [1:0] s_axi_bresp,s_axi_rresp;
 wire [31:0] s_axi_rdata;
 reg adc_clk=0,adc_valid=0,m_axis_tready=1;
 reg [31:0] adc_iq=0;
 integer adc_half=39;
 always begin #(adc_half) adc_clk=~adc_clk;end
 wire adc_armed,adc_full,adc_overflow,fault;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 wire m_axis_tvalid,m_axis_tlast;
 pmw_receiver_controlled #(.N(256),.SHIFT(0),.CHANNELS(4),.IQ_CHANNELS(1),.FIFO_AW(2),
 .MASK(256'hf),.DIGITAL_MASK(256'h8),.DIGITAL_IDS(4'h8),.PROFILE_ID(32'h12345678),
 .COEFF_FILE("channelizer.mem"),.TWIDDLE_FILE("twiddle.mem")) dut(.*);
 integer delivered=0,sent=0;
 reg check_order=0;
 always @(posedge clk) if(check_order && dut.receiver_inst.core_valid && !dut.receiver_inst.rst && !dut.receiver_fault) begin
   if(dut.receiver_inst.core_iq!==32'h12340000+delivered) $fatal(1,"controlled ADC order");
   delivered=delivered+1;
 end
 task send_samples(input integer total);
 integer sample_index;
 begin
   for(sample_index=0;sample_index<total;sample_index=sample_index+1) begin
     @(negedge adc_clk);adc_valid=1;adc_iq=32'h12340000+sent;sent=sent+1;
   end
   @(negedge adc_clk);adc_valid=0;
 end endtask
 task send_aw(input [4:0] addr_arg);
 begin
   @(negedge clk);s_axi_awaddr=addr_arg;s_axi_awvalid=1;
   @(posedge clk);while(!s_axi_awready) @(posedge clk);
   @(negedge clk);s_axi_awvalid=0;
 end endtask
 task send_w(input [31:0] data_arg,input [3:0] strobe_arg);
 begin
   @(negedge clk);s_axi_wdata=data_arg;s_axi_wstrb=strobe_arg;s_axi_wvalid=1;
   @(posedge clk);while(!s_axi_wready) @(posedge clk);
   @(negedge clk);s_axi_wvalid=0;
 end endtask
 task write_reg(input [4:0] addr_arg,input [31:0] data_arg,input [3:0] strobe_arg,input [1:0] resp_arg,input reverse_order);
 begin
   if(reverse_order) begin send_w(data_arg,strobe_arg);repeat(3) @(negedge clk);send_aw(addr_arg);end
   else begin send_aw(addr_arg);repeat(3) @(negedge clk);send_w(data_arg,strobe_arg);end
   while(!s_axi_bvalid) @(negedge clk);
   repeat(4) begin
     if(!s_axi_bvalid || s_axi_bresp!==resp_arg || s_axi_awready || s_axi_wready) $fatal(1,"write response stall");
     @(negedge clk);
   end
   s_axi_bready=1;@(negedge clk);s_axi_bready=0;
 end endtask
 task read_reg(input [4:0] addr_arg,input [31:0] expect_data,input [1:0] resp_arg);
 begin
   @(negedge clk);s_axi_araddr=addr_arg;s_axi_arvalid=1;
   @(posedge clk);while(!s_axi_arready) @(posedge clk);
   @(negedge clk);s_axi_arvalid=0;s_axi_araddr=5'h1f;
   repeat(4) begin
     if(!s_axi_rvalid || s_axi_rdata!==expect_data || s_axi_rresp!==resp_arg || s_axi_arready) $fatal(1,"read response stall");
     @(negedge clk);
   end
   s_axi_rready=1;@(negedge clk);s_axi_rready=0;
 end endtask
 initial begin
   repeat(3) @(negedge clk);rst=0;
   repeat(20) @(negedge adc_clk);
   read_reg(0,32'h504d5731,0);read_reg(8,32'h12345678,0);
   read_reg(5'h0c,2,0);
   if(adc_armed || m_axis_tvalid) $fatal(1,"activity during reset");
   write_reg(5'h14,1,15,0,0);
   read_reg(5'h10,1,0);
   wait(adc_armed);check_order=1;send_samples(512);
   wait(delivered==sent);
   if(fault) $fatal(1,"unexpected first epoch fault");
   check_order=0;adc_half=1;send_samples(100);wait(fault);
   repeat(10) @(negedge clk);
   read_reg(5'h0c,4,0);
   if(m_axis_tvalid || adc_armed) $fatal(1,"stream after fault");
   adc_half=39;
   write_reg(5'h14,0,15,0,1);
   repeat(20) @(negedge adc_clk);
   read_reg(5'h0c,2,0);
   sent=0;delivered=0;
   write_reg(5'h14,1,15,0,0);
   read_reg(5'h10,2,0);
   wait(adc_armed);check_order=1;send_samples(256);
   wait(delivered==sent);check_order=0;
   if(fault) $fatal(1,"restart fault");
   write_reg(5'h14,0,15,0,1);
   repeat(20) @(negedge adc_clk);
   read_reg(5'h0c,2,0);
   if(adc_armed || m_axis_tvalid) $fatal(1,"stop failed");
   $display("PASS controlled receiver start fault restart stop");$finish;
 end
 initial begin #2000000;$fatal(1,"timeout");end
endmodule
