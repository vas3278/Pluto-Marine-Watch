// One ADC reset synchronizer: assertion works even with no ADC clock; release
// is local. A fresh token travels over a separate registered CDC handshake.
/* A legal reset_request is core-clock-aligned and held until reset_ready
 * (the epoch controller cannot start and issue a new stop without that ACK).
 */
module pmw_epoch_reset_cdc(
 input wire clk,adc_clk,reset_request,
 output wire reset_ready,adc_enable
);
 (* ASYNC_REG="TRUE" *) reg [1:0] hold_sync=2'b11;
 reg request_delayed=0,request_token=0;
 (* ASYNC_REG="TRUE" *) reg [1:0] request_token_sync=2'b00;
 reg [1:0] adc_hold_count=0;
 reg adc_reset_ack=0;
 (* ASYNC_REG="TRUE" *) reg [1:0] ack_sync=2'b00;

 always @(posedge adc_clk or posedge reset_request)
   if(reset_request) hold_sync<=2'b11;
   else hold_sync<={hold_sync[0],1'b0};

 always @(posedge clk) begin
   request_delayed<=reset_request;
   if(reset_request&&!request_delayed) request_token<=!request_token;
   ack_sync<={ack_sync[0],adc_reset_ack};
 end

 always @(posedge adc_clk) begin
   request_token_sync<={request_token_sync[0],request_token};
   if(request_token_sync[1]==adc_reset_ack) adc_hold_count<=0;
   else if(adc_hold_count==3) begin
     adc_reset_ack<=request_token_sync[1];
     adc_hold_count<=0;
   end else adc_hold_count<=adc_hold_count+1'b1;
 end

 // request_delayed filters the cycle before the core has launched the token.
 assign reset_ready=reset_request&&request_delayed&&(ack_sync[1]==request_token);
 assign adc_enable=!hold_sync[1];
endmodule
