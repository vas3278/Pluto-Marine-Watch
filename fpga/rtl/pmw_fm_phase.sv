// Vectoring CORDIC, 18 stages, one sample per clock.
// Phase units: pi = 2^22; signed 24-bit output. No amplitude normalization required.
module pmw_fm_phase #(
 parameter integer W=9,ITER=18
)(
 input wire clk,rst,valid,phase_valid,
 input wire [W-1:0] bin,
 input wire [63:0] frame_index,
 input wire signed [48:0] dot,cross_product,
 input wire [48:0] power,
 output wire out_valid,out_phase_valid,
 output wire [W-1:0] out_bin,
 output wire [63:0] out_frame,
 output wire signed [23:0] phase,
 output wire [48:0] out_power
);
 function automatic signed [23:0] angle_step(input integer k);
 begin
 case(k)
 0: angle_step=24'sd1048576;
 1: angle_step=24'sd619011;
 2: angle_step=24'sd327068;
 3: angle_step=24'sd166025;
 4: angle_step=24'sd83335;
 5: angle_step=24'sd41708;
 6: angle_step=24'sd20859;
 7: angle_step=24'sd10430;
 8: angle_step=24'sd5215;
 9: angle_step=24'sd2608;
 10: angle_step=24'sd1304;
 11: angle_step=24'sd652;
 12: angle_step=24'sd326;
 13: angle_step=24'sd163;
 14: angle_step=24'sd81;
 15: angle_step=24'sd41;
 16: angle_step=24'sd20;
 17: angle_step=24'sd10;
 default: angle_step=0;
 endcase
 end
 endfunction
 reg signed [52:0] x[0:ITER],y[0:ITER];
 reg signed [23:0] z[0:ITER];
 reg [ITER:0] v,g;
 reg [W-1:0] bin_pipe[0:ITER];
 reg [63:0] frames[0:ITER];
 reg [48:0] powers[0:ITER];
 wire signed [52:0] dx={{4{dot[48]}},dot},dy={{4{cross_product[48]}},cross_product};
 always @(posedge clk) begin
 if(rst) begin v[0]<=0;g[0]<=0;end
 else begin
 v[0]<=valid;g[0]<=phase_valid&&(dot!=0||cross_product!=0);
 if(valid) begin
 x[0]<=dot<0?-dx:dx;y[0]<=dot<0?-dy:dy;
 z[0]<=dot<0?(cross_product<0?-24'sd4194304:24'sd4194304):24'sd0;
 bin_pipe[0]<=bin;frames[0]<=frame_index;powers[0]<=power;
 end
 end
 end
 genvar j;
 generate for(j=0;j<ITER;j=j+1) begin: stage
 always @(posedge clk) begin
 if(rst) begin v[j+1]<=0;g[j+1]<=0;end
 else begin
 v[j+1]<=v[j];g[j+1]<=g[j];
 if(v[j]) begin
 if(y[j]>0) begin
 x[j+1]<=x[j]+(y[j]>>>j);y[j+1]<=y[j]-(x[j]>>>j);z[j+1]<=z[j]+angle_step(j);
 end else if(y[j]<0) begin
 x[j+1]<=x[j]-(y[j]>>>j);y[j+1]<=y[j]+(x[j]>>>j);z[j+1]<=z[j]-angle_step(j);
 end else begin x[j+1]<=x[j];y[j+1]<=y[j];z[j+1]<=z[j];end
 bin_pipe[j+1]<=bin_pipe[j];frames[j+1]<=frames[j];powers[j+1]<=powers[j];
 end
 end
 end
 end endgenerate
 assign out_valid=v[ITER];assign out_phase_valid=g[ITER];
 assign out_bin=bin_pipe[ITER];assign out_frame=frames[ITER];assign out_power=powers[ITER];
 assign phase=!g[ITER]?24'sd0:z[ITER];
endmodule

// Standard-only folded vectoring CORDIC. The LUTRAM FIFO absorbs a full
// 36-route burst. Two clocks per rotation split barrel shift from addition.
module pmw_fm_phase_folded #(parameter integer W=9)(
 input wire clk,rst,valid,phase_valid,
 input wire [W-1:0] bin,
 input wire [63:0] frame_index,
 input wire signed [48:0] dot,cross_product,
 input wire [48:0] power,
 output reg out_valid,out_phase_valid,
 output reg [W-1:0] out_bin,
 output reg [63:0] out_frame,
 output reg signed [23:0] phase,
 output reg [48:0] out_power,
 output reg overflow
);
 function automatic signed [23:0] angle_step(input integer k);
 begin
 case(k)
 0: angle_step=24'sd1048576;
 1: angle_step=24'sd619011;
 2: angle_step=24'sd327068;
 3: angle_step=24'sd166025;
 4: angle_step=24'sd83335;
 5: angle_step=24'sd41708;
 6: angle_step=24'sd20859;
 7: angle_step=24'sd10430;
 8: angle_step=24'sd5215;
 9: angle_step=24'sd2608;
 10: angle_step=24'sd1304;
 11: angle_step=24'sd652;
 12: angle_step=24'sd326;
 13: angle_step=24'sd163;
 14: angle_step=24'sd81;
 15: angle_step=24'sd41;
 16: angle_step=24'sd20;
 17: angle_step=24'sd10;
 default: angle_step=0;
 endcase
 end
 endfunction

 localparam [1:0] IDLE=0,PREP=1,SHIFT=2,ROTATE=3;
 localparam integer WIDTH=W+212;
 (* ram_style="distributed" *) reg [WIDTH-1:0] fifo[0:63];
 reg [6:0] wr,rd;
 reg [1:0] state;
 wire full=(wr-rd)==7'd64;
 wire dequeue=state==IDLE&&wr!=rd;
 wire enqueue=valid&&(!full||dequeue);
 reg signed [48:0] raw_x,raw_y;
 reg good;
 reg [W-1:0] work_bin;
 reg [63:0] work_frame;
 reg [48:0] work_power;
 wire signed [52:0] dx={{4{raw_x[48]}},raw_x},dy={{4{raw_y[48]}},raw_y};
 reg signed [52:0] x,y,shift_x,shift_y;
 reg signed [23:0] z,step_angle;
 reg [4:0] step_idx;
 wire signed [23:0] next_z=y>0?z+step_angle:y<0?z-step_angle:z;
 always @(posedge clk) if(!rst&&enqueue)
 fifo[wr[5:0]]<={phase_valid,bin,frame_index,dot,cross_product,power};
 always @(posedge clk) begin
 if(rst) begin
 wr<=0;rd<=0;state<=IDLE;overflow<=0;out_valid<=0;out_phase_valid<=0;
 end else begin
 out_valid<=0;out_phase_valid<=0;
 if(enqueue) wr<=wr+1'b1;
 if(valid&&!enqueue) overflow<=1;
 case(state)
 IDLE: if(dequeue) begin
 {good,work_bin,work_frame,raw_x,raw_y,work_power}<=fifo[rd[5:0]];
 rd<=rd+1'b1;state<=PREP;
 end
 PREP: begin
 x<=raw_x<0?-dx:dx;
 y<=raw_x<0?-dy:dy;
 z<=raw_x<0?(raw_y<0?-24'sd4194304:24'sd4194304):24'sd0;
 good<=good&&(raw_x!=0||raw_y!=0);step_idx<=0;state<=SHIFT;
 end
 SHIFT: begin
 shift_x<=x>>>step_idx;shift_y<=y>>>step_idx;step_angle<=angle_step(int'(step_idx));state<=ROTATE;
 end
 ROTATE: begin
 if(y>0) begin x<=x+shift_y;y<=y-shift_x;end
 else if(y<0) begin x<=x-shift_y;y<=y+shift_x;end
 z<=next_z;
 if(step_idx==17) begin
 out_valid<=1;out_phase_valid<=good;phase<=good?next_z:24'sd0;
 out_bin<=work_bin;out_frame<=work_frame;out_power<=work_power;state<=IDLE;
 end else begin step_idx<=step_idx+1'b1;state<=SHIFT;end
 end
 endcase
 end
 end
endmodule
