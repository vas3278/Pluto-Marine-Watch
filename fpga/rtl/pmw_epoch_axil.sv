// AXI4-Lite slave, single outstanding read and write, same clock as epoch core.
module pmw_epoch_axil(
 input wire clk,rst,
 input wire [4:0] s_axi_awaddr,
 input wire s_axi_awvalid,
 output wire s_axi_awready,
 input wire [31:0] s_axi_wdata,
 input wire [3:0] s_axi_wstrb,
 input wire s_axi_wvalid,
 output wire s_axi_wready,
 output reg [1:0] s_axi_bresp,
 output reg s_axi_bvalid,
 input wire s_axi_bready,
 input wire [4:0] s_axi_araddr,
 input wire s_axi_arvalid,
 output wire s_axi_arready,
 output reg [31:0] s_axi_rdata,
 output reg [1:0] s_axi_rresp,
 output reg s_axi_rvalid,
 input wire s_axi_rready,
 input wire datapath_fault,reset_ready,
 input wire [31:0] profile_id,
 output wire datapath_reset,run_enable,fault_latched,
 output wire [31:0] epoch_count
);
 reg aw_pending,w_pending;
 reg [4:0] aw_saved;
 reg [31:0] data_saved;
 reg [3:0] strb_saved;
 wire [31:0] rd_data;
 wire cmd_write=aw_pending && w_pending && !s_axi_bvalid &&
                aw_saved==5'h14 && strb_saved==4'hf && data_saved<=1;
 assign s_axi_awready=!rst && !aw_pending && !s_axi_bvalid;
 assign s_axi_wready=!rst && !w_pending && !s_axi_bvalid;
 assign s_axi_arready=!rst && !s_axi_rvalid;
 pmw_epoch_control core_inst(.clk(clk),.rst(rst),.cmd_write(cmd_write),
   .cmd_data(data_saved),.datapath_fault(datapath_fault),.reset_ready(reset_ready),
   .profile_id(profile_id),.rd_addr(s_axi_araddr),.rd_data(rd_data),
   .datapath_reset(datapath_reset),.run_enable(run_enable),
   .fault_latched(fault_latched),.epoch_count(epoch_count));
 always @(posedge clk) begin
   if(rst) begin
     aw_pending<=0;w_pending<=0;aw_saved<=0;data_saved<=0;strb_saved<=0;
     s_axi_bvalid<=0;s_axi_bresp<=0;s_axi_rvalid<=0;s_axi_rresp<=0;s_axi_rdata<=0;
   end else begin
     if(s_axi_awvalid && s_axi_awready) begin aw_saved<=s_axi_awaddr;aw_pending<=1;end
     if(s_axi_wvalid && s_axi_wready) begin data_saved<=s_axi_wdata;strb_saved<=s_axi_wstrb;w_pending<=1;end
     if(s_axi_bvalid && s_axi_bready) s_axi_bvalid<=0;
     if(aw_pending && w_pending && !s_axi_bvalid) begin
       aw_pending<=0;w_pending<=0;s_axi_bvalid<=1;
       s_axi_bresp<=cmd_write?2'b00:2'b10;
     end
     if(s_axi_rvalid && s_axi_rready) s_axi_rvalid<=0;
     if(s_axi_arvalid && s_axi_arready) begin
       s_axi_rvalid<=1;s_axi_rdata<=rd_data;
       case(s_axi_araddr)
         5'h00,5'h04,5'h08,5'h0c,5'h10:s_axi_rresp<=0;
         default:s_axi_rresp<=2'b10;
       endcase
     end
   end
 end
endmodule
