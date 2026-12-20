`timescale 1ns/1ps
module tb_epoch_axil;
 reg clk=0; always #5 clk=~clk;
 reg rst=1;
 reg [4:0] s_axi_awaddr=0,s_axi_araddr=0;
 reg s_axi_awvalid=0,s_axi_wvalid=0,s_axi_bready=0,s_axi_arvalid=0,s_axi_rready=0;
 reg [31:0] s_axi_wdata=0;
 reg [3:0] s_axi_wstrb=0;
 wire s_axi_awready,s_axi_wready,s_axi_bvalid,s_axi_arready,s_axi_rvalid;
 wire [1:0] s_axi_bresp,s_axi_rresp;
 wire [31:0] s_axi_rdata,epoch_count;
 reg datapath_fault=0,reset_ready=0;
 wire [31:0] profile_id=32'h12345678;
 wire datapath_reset,run_enable,fault_latched;
 pmw_epoch_axil dut(.route_lookup_id(7'd0),.route_count(),.route_lookup_bin(),.route_lookup_valid(),.route_lookup_digital(),.*);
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
   read_reg(0,32'h504d5731,0);read_reg(4,1,0);read_reg(8,profile_id,0);
   write_reg(5'h14,1,15,0,0);
   if(run_enable || epoch_count!=0) $fatal(1,"start without reset ready");
   reset_ready=1;repeat(20) @(negedge clk);
   read_reg(5'h0c,2,0);
   write_reg(5'h14,1,3,2,1);
   write_reg(5'h10,1,15,2,0);
   write_reg(5'h14,2,15,2,0);
   if(run_enable) $fatal(1,"invalid command started");
   write_reg(5'h14,1,15,0,1);
   read_reg(5'h10,1,0);read_reg(5'h0c,1,0);
   write_reg(5'h14,1,15,0,0);
   if(epoch_count!=1) $fatal(1,"duplicate epoch");
   @(negedge clk);datapath_fault=1;@(negedge clk);datapath_fault=0;
   read_reg(5'h0c,4,0);
   write_reg(5'h14,1,15,0,1);
   if(run_enable || !fault_latched) $fatal(1,"fault bypass");
   write_reg(5'h14,0,15,0,0);
   repeat(20) @(negedge clk);
   write_reg(5'h14,1,15,0,1);
   read_reg(5'h10,2,0);read_reg(5'h1c,0,2);
   if(datapath_reset || !run_enable || fault_latched) $fatal(1,"restart failed");
   $display("PASS epoch AXI-Lite");$finish;
 end
 initial begin #20000;$fatal(1,"timeout");end
endmodule
