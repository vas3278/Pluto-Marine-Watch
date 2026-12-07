// Processing-domain reset request; ADC clock must run before START.
// Acknowledge only after ADC has observed reset for four local edges.
module pmw_epoch_reset_cdc(
 input wire clk,adc_clk,reset_request,
 output wire reset_ready,adc_enable
);
 (* ASYNC_REG="TRUE" *) reg [1:0] hold_sync;
 reg [2:0] adc_hold_count=0;
 reg adc_reset_ack=0;
 (* ASYNC_REG="TRUE" *) reg [1:0] ack_sync;
 always @(posedge adc_clk or posedge reset_request)
   if(reset_request) hold_sync<=2'b11;
   else hold_sync<={hold_sync[0],1'b0};
 always @(posedge adc_clk or negedge reset_request) begin
   if(!reset_request) begin adc_hold_count<=0;adc_reset_ack<=0;end
   else begin
     if(adc_hold_count<4) adc_hold_count<=adc_hold_count+1'b1;
     if(adc_hold_count==3) adc_reset_ack<=1;
   end
 end
 always @(posedge clk or negedge reset_request)
   if(!reset_request) ack_sync<=0;
   else ack_sync<={ack_sync[0],adc_reset_ack};
 assign reset_ready=reset_request && ack_sync[1];
 assign adc_enable=!hold_sync[1];
endmodule
