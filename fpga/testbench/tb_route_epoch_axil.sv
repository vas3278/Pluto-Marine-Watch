`timescale 1ns/1ps
module tb_route_epoch_axil;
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
 reg [6:0] route_lookup_id=0;
 wire [7:0] route_count;
 wire [8:0] route_lookup_bin;
 wire route_lookup_valid,route_lookup_digital;
 pmw_epoch_axil #(.DYNAMIC_ROUTES(1)) dut(.*);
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
 integer k;
 task stage_all(input integer all_digital);
 begin
   write_reg(5'h18,32'h10000024,15,0,0);
   write_reg(5'h14,1,15,2,0); // cannot start during a transaction
   for(k=0;k<36;k=k+1)
     write_reg(5'h18,32'h20000000|(10+2*k)|((all_digital||(k%2!=0))?32'h200:0),15,0,0);
   write_reg(5'h18,32'h30000000,15,0,1);
 end endtask
 initial begin
   repeat(3) @(negedge clk);rst=0;reset_ready=1;
   repeat(20) @(negedge clk);
   read_reg(5'h18,0,0);
   write_reg(5'h14,1,15,2,0);
   if(run_enable) $fatal(1,"started without a route bank");
   stage_all(1);
   read_reg(5'h18,32'h00012424,0);
   write_reg(5'h18,32'h40000023,15,0,1);
   read_reg(5'h1c,32'h650,0); // route 35, bin 80, digital, valid
   route_lookup_id=35;
   @(negedge clk);
   if(!route_lookup_valid||!route_lookup_digital||route_lookup_bin!=80||route_count!=36)
     $fatal(1,"active lookup");
   write_reg(5'h14,1,15,0,0);
   if(!run_enable) $fatal(1,"did not start with committed bank");
   write_reg(5'h18,32'h10000001,15,2,0); // live mutation denied
   read_reg(5'h18,32'h00012424,0);
   write_reg(5'h14,0,15,0,0);
   repeat(20) @(negedge clk);
   read_reg(5'h18,32'h00012424,0); // epoch stop preserves bank
   write_reg(5'h18,32'h10000025,15,0,0); // 37 cannot replace active
   read_reg(5'h18,32'h00052424,0);
   write_reg(5'h14,1,15,2,0); // bad staged plan cannot start
   write_reg(5'h18,32'h10000002,15,0,0);
   write_reg(5'h18,32'h20000006,15,0,0);
   write_reg(5'h18,32'h20000006,15,0,0); // duplicate
   read_reg(5'h18,32'h00052424,0);
   write_reg(5'h18,32'h10000002,15,0,0);
   write_reg(5'h18,32'h20000006,15,0,0);
   write_reg(5'h18,32'h30000000,15,0,0); // incomplete
   read_reg(5'h18,32'h00052424,0);
   stage_all(0);
   read_reg(5'h18,32'h00011224,0);
   write_reg(5'h18,32'h40000000,15,0,0);
   read_reg(5'h1c,32'h40a,0); // first route voice
   write_reg(5'h18,32'h40000001,15,0,0);
   read_reg(5'h1c,32'h60c,0); // second route digital
   rst=1;repeat(4) @(negedge clk);rst=0;
   read_reg(5'h18,0,0);
   $display("PASS Standard route bank AXI-Lite");$finish;
 end
 initial begin #100000;$fatal(1,"timeout");end
endmodule
