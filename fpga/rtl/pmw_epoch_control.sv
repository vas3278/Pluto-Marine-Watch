// Register core in processing-clock domain. AXI-Lite bridge and ADC reset CDC separate.
module pmw_epoch_control(
 input wire clk,rst,cmd_write,datapath_fault,reset_ready,
 input wire [31:0] cmd_data,profile_id,
 input wire [4:0] rd_addr,
 output reg [31:0] rd_data,
 output wire datapath_reset,
 output reg run_enable,fault_latched,
 output reg [31:0] epoch_count
);
 reg [3:0] reset_cycles;
 assign datapath_reset = !run_enable;
 always @(posedge clk) begin
   if(rst) begin
     run_enable<=0; fault_latched<=0; epoch_count<=0; reset_cycles<=0;
   end else begin
     if(!run_enable && reset_cycles!=15) reset_cycles<=reset_cycles+1'b1;
     if(cmd_write && cmd_data==32'd0) begin
       run_enable<=0; fault_latched<=0; reset_cycles<=0;
     end else if(run_enable && datapath_fault) begin
       run_enable<=0; fault_latched<=1; reset_cycles<=0;
     end else if(cmd_write && cmd_data==32'd1 && !run_enable &&
                 !fault_latched && reset_cycles==15 && reset_ready && !datapath_fault) begin
       run_enable<=1; epoch_count<=epoch_count+1'b1;
     end
   end
 end
 always @* begin
   case(rd_addr)
     5'h00: rd_data=32'h504d5731;
     5'h04: rd_data=32'd1;
     5'h08: rd_data=profile_id;
     5'h0c: rd_data={29'b0,fault_latched,(reset_cycles==15 && reset_ready && !run_enable && !fault_latched),run_enable};
     5'h10: rd_data=epoch_count;
     default: rd_data=0;
   endcase
 end
endmodule
