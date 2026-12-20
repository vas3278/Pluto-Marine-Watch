// AXI4-Lite slave, single outstanding read and write, same clock as epoch core.
module pmw_epoch_axil #(
 parameter integer DYNAMIC_ROUTES=0,ROUTE_N=512,ROUTE_CAPACITY=36
)(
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
 output wire [31:0] epoch_count,
 input wire [6:0] route_lookup_id,
 output wire [7:0] route_count,
 output wire [$clog2(ROUTE_N)-1:0] route_lookup_bin,
 output wire route_lookup_valid,route_lookup_digital
);
 reg aw_pending,w_pending;
 reg [4:0] aw_saved;
 reg [31:0] data_saved;
 reg [3:0] strb_saved;
 wire [31:0] rd_data;
 localparam integer ROUTE_W=$clog2(ROUTE_N);
 wire route_active,route_busy,route_error,readback_valid,readback_digital;
 wire [7:0] route_digital_count;
 wire [ROUTE_W-1:0] readback_bin;
 reg [6:0] readback_id;
 wire route_stopped=!run_enable&&reset_ready;
 wire write_pending=aw_pending&&w_pending&&!s_axi_bvalid&&strb_saved==4'hf;
 wire cmd_write=write_pending&&aw_saved==5'h14&&data_saved<=1&&
                (!DYNAMIC_ROUTES||data_saved==0||(route_active&&!route_busy&&!route_error&&reset_ready));
 wire route_cmd=write_pending&&DYNAMIC_ROUTES&&aw_saved==5'h18;
 wire begin_route=route_cmd&&route_stopped&&data_saved[31:8]==24'h100000;
 wire write_route=route_cmd&&route_stopped&&data_saved[31:10]==22'h080000&&data_saved[8:0]<ROUTE_N;
 wire commit_route=route_cmd&&route_stopped&&data_saved==32'h30000000;
 wire select_route=route_cmd&&data_saved[31:7]==25'h0800000&&data_saved[6:0]<ROUTE_CAPACITY;
 wire okay_write=cmd_write||begin_route||write_route||commit_route||select_route;
 wire [31:0] route_status={13'b0,route_error,route_busy,route_active,route_digital_count,route_count};
 wire [31:0] route_readback={21'b0,readback_valid,readback_digital,{{(9-ROUTE_W){1'b0}},readback_bin}};
 generate if(DYNAMIC_ROUTES) begin: runtime_routes
   pmw_route_bank #(.N(ROUTE_N),.CAPACITY(ROUTE_CAPACITY)) bank(
     .clk(clk),.reset_all(rst),.receiver_stopped(route_stopped),
     .stage_begin(begin_route),.stage_write(write_route),.stage_commit(commit_route),
     .stage_bin(data_saved[ROUTE_W-1:0]),.stage_digital(data_saved[9]),.stage_count(data_saved[7:0]),
     .active_valid(route_active),.stage_busy(route_busy),.stage_error(route_error),
     .active_count(route_count),.active_digital_count(route_digital_count),
     .lookup_id(route_lookup_id),.lookup_bin(route_lookup_bin),
     .lookup_digital(route_lookup_digital),.lookup_valid(route_lookup_valid),
     .readback_id(readback_id),.readback_bin(readback_bin),
     .readback_digital(readback_digital),.readback_valid(readback_valid));
 end else begin: no_runtime_routes
   assign {route_error,route_busy,route_active,route_digital_count,route_count}=0;
   assign {readback_valid,readback_digital,readback_bin}=0;
   assign {route_lookup_valid,route_lookup_digital,route_lookup_bin}=0;
 end endgenerate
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
     aw_pending<=0;w_pending<=0;aw_saved<=0;data_saved<=0;strb_saved<=0;readback_id<=0;
     s_axi_bvalid<=0;s_axi_bresp<=0;s_axi_rvalid<=0;s_axi_rresp<=0;s_axi_rdata<=0;
   end else begin
     if(s_axi_awvalid && s_axi_awready) begin aw_saved<=s_axi_awaddr;aw_pending<=1;end
     if(s_axi_wvalid && s_axi_wready) begin data_saved<=s_axi_wdata;strb_saved<=s_axi_wstrb;w_pending<=1;end
     if(s_axi_bvalid && s_axi_bready) s_axi_bvalid<=0;
     if(aw_pending && w_pending && !s_axi_bvalid) begin
       aw_pending<=0;w_pending<=0;s_axi_bvalid<=1;
       s_axi_bresp<=okay_write?2'b00:2'b10;
       if(select_route) readback_id<=data_saved[6:0];
     end
     if(s_axi_rvalid && s_axi_rready) s_axi_rvalid<=0;
     if(s_axi_arvalid && s_axi_arready) begin
       s_axi_rvalid<=1;
       s_axi_rdata<=DYNAMIC_ROUTES&&s_axi_araddr==5'h18 ? route_status :
                    DYNAMIC_ROUTES&&s_axi_araddr==5'h1c ? route_readback : rd_data;
       case(s_axi_araddr)
         5'h00,5'h04,5'h08,5'h0c,5'h10:s_axi_rresp<=0;
         5'h18,5'h1c:s_axi_rresp<=DYNAMIC_ROUTES?2'b00:2'b10;
         default:s_axi_rresp<=2'b10;
       endcase
     end
   end
 end
endmodule
