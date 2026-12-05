// Two route banks. Configuration is accepted only with the receiver held
// stopped. Dense route IDs are implicit list positions, sorted by FFT bin.
// No live change of active bank. A rejected transaction leaves active intact.
module pmw_route_bank #(
 parameter integer N=512,W=$clog2(N),CAPACITY=96,IDW=7
)(
 input wire clk,reset_all,receiver_stopped,
 input wire stage_begin,stage_write,stage_commit,
 input wire [W-1:0] stage_bin,
 input wire stage_digital,
 input wire [IDW:0] stage_count,
 output reg active_valid,stage_busy,stage_error,
 output reg [IDW:0] active_count,active_digital_count,
 input wire [IDW-1:0] lookup_id,
 output wire [W-1:0] lookup_bin,
 output wire lookup_digital,lookup_valid,
 input wire [IDW-1:0] readback_id,
 output wire [W-1:0] readback_bin,
 output wire readback_digital,readback_valid
);
 reg active_bank;
 reg [W:0] route_mem[0:2*CAPACITY-1];
 reg [IDW:0] staged_used,staged_digital,requested_count;
 reg [W-1:0] prior_bin;
 wire [IDW:0] active_base=active_bank?CAPACITY:0;
 wire [IDW:0] staged_base=active_bank?0:CAPACITY;
 assign lookup_valid=active_valid&&lookup_id<active_count;
 assign readback_valid=active_valid&&readback_id<active_count;
 assign {lookup_digital,lookup_bin}=lookup_valid?route_mem[active_base+lookup_id]:{(W+1){1'b0}};
 assign {readback_digital,readback_bin}=readback_valid?route_mem[active_base+readback_id]:{(W+1){1'b0}};
 always @(posedge clk) begin
   if(reset_all) begin
     active_bank<=0;active_valid<=0;active_count<=0;active_digital_count<=0;
     stage_busy<=0;stage_error<=0;staged_used<=0;staged_digital<=0;requested_count<=0;prior_bin<=0;
   end else if(!receiver_stopped) begin
     if(stage_busy||stage_begin||stage_write||stage_commit) begin stage_error<=1;stage_busy<=0;end
   end else if((stage_begin&&stage_write)||(stage_begin&&stage_commit)||(stage_write&&stage_commit)) begin
     stage_error<=1;stage_busy<=0;
   end else if(stage_begin) begin
     stage_error<=stage_count==0||stage_count>CAPACITY;
     stage_busy<=stage_count!=0&&stage_count<=CAPACITY;
     requested_count<=stage_count;staged_used<=0;staged_digital<=0;prior_bin<=0;
   end else if(stage_write) begin
     if(!stage_busy||stage_error||staged_used>=requested_count||
        (staged_used!=0&&stage_bin<=prior_bin)) begin stage_error<=1;stage_busy<=0;end
     else begin
       route_mem[staged_base+staged_used]<={stage_digital,stage_bin};
       prior_bin<=stage_bin;staged_used<=staged_used+1'b1;
       if(stage_digital) staged_digital<=staged_digital+1'b1;
     end
   end else if(stage_commit) begin
     if(!stage_busy||stage_error||staged_used!=requested_count) begin stage_error<=1;stage_busy<=0;end
     else begin
       active_bank<=!active_bank;active_valid<=1;active_count<=staged_used;
       active_digital_count<=staged_digital;stage_busy<=0;
     end
   end
 end
endmodule
