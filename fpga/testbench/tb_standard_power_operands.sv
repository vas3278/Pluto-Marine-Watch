// Feed accepted native receiver routes directly at the FFT/core boundary.
// Exercise signed squaring, metadata, input bubbles, and reset in flight.
module tb_standard_power_operands;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,send=0;
 reg [5:0] route_id=0;
 reg [63:0] frame=0;
 reg signed [23:0] si=0,sq=0;
 pmw_receiver_core #(.N(512),.IDW(6),.CHANNELS(30),.DYNAMIC_ROUTES(1)) dut(
 .clk(clk),.rst(rst),.adc_valid(1'b0),.adc_iq(32'd0),.route_count(8'd30),
 .route_lookup_bin(9'd0),.route_lookup_valid(1'b0),.route_lookup_digital(1'b0),
 .pcm_ready(1'b1),.digital_ready(1'b1));
 initial begin
 force dut.sample_accept=send;
 force dut.sample_i=si;
 force dut.sample_q=sq;
 force dut.sample_frame=frame;
 force dut.dense_id=route_id;
 end
 reg first_valid=0,second_valid=0;
 reg [118:0] first_data,second_data;
 reg signed [47:0] i_sq,q_sq;
 integer n,n_checked=0;
 always @(posedge clk) begin
 if(rst) begin first_valid<=0;second_valid<=0;end
 else begin
 first_valid<=send;second_valid<=first_valid;
 if(send) begin
 i_sq=si*si;q_sq=sq*sq;
 first_data<={route_id,frame,({1'b0,i_sq}+{1'b0,q_sq})};
 end
 second_data<=first_data;
 end
 #1;
 if(dut.power_valid!==second_valid) $fatal(1,"power validity/reset alignment");
 if(second_valid) begin
 if({dut.power_channel,dut.power_frame,dut.route_power}!==second_data)
 $fatal(1,"power I/Q metadata mismatch");
 n_checked=n_checked+1;
 end
 end
 initial begin
 repeat(2) @(negedge clk);rst=0;
 for(n=0;n<412;n=n+1) begin
 send=n%5!=0;route_id=n%30;frame=64'h1234567800000000+n*256;
 si=$random;sq=$random;
 if(n==1) begin si=24'sh800000;sq=24'sh800000;end
 if(n==2) begin si=24'sh7fffff;sq=24'sh7fffff;end
 @(negedge clk);
 end
 rst=1;send=0;repeat(2) @(negedge clk);rst=0;
 send=1;route_id=29;si=3;sq=-4;frame=64'h9876543210;
 @(negedge clk);send=0;repeat(4) @(negedge clk);
 if(n_checked!=329) $fatal(1,"valid vector count %0d",n_checked);
 $display("PASS Standard power operands %0d aligned input samples including reset",n_checked);$finish;
 end
endmodule
