// AXI-stream transport: two 64-bit beats per selected complex sample.
// Beat 0: absolute input frame start. Beat 1: reserved[63:57], bin[56:48], Q[47:24], I[23:0].
// TLAST terminates a complete sample record. One-entry elastic buffer.
module pmw_iq_axis #(
 parameter integer W=9
)(
 input wire clk,rst,
 input wire valid,
 output wire ready,
 input wire [W-1:0] bin,
 input wire [63:0] frame_index,
 input wire signed [23:0] iq_i,iq_q,
 output wire [63:0] m_axis_tdata,
 output wire [7:0] m_axis_tkeep,
 output wire m_axis_tvalid,m_axis_tlast,
 input wire m_axis_tready
);
 reg occupied,second;
 reg [63:0] timestamp,payload;
 wire pop=occupied&&second&&m_axis_tready;
 assign ready=!occupied||pop;
 assign m_axis_tdata=second?payload:timestamp;
 assign m_axis_tvalid=occupied;
 assign m_axis_tlast=occupied&&second;
 assign m_axis_tkeep=8'hff;
 always @(posedge clk) begin
 if(rst) begin occupied<=0;second<=0;timestamp<=0;payload<=0;end
 else begin
 if(occupied&&m_axis_tready) begin
 if(second) begin occupied<=0;second<=0;end
 else second<=1;
 end
 if(valid&&ready) begin
 occupied<=1;second<=0;timestamp<=frame_index;
 payload<={{(16-W){1'b0}},bin,iq_q,iq_i};
 end
 end
 end
endmodule
