// Separate two-clock synthesis target; board clock constraints still required.
module pmw_receiver_cdc_synth(
 input wire epoch_reset,adc_clk,clk,adc_enable,adc_valid,
 input wire [31:0] adc_iq,
 output wire adc_armed,adc_full,adc_overflow,
 output wire [63:0] m_axis_tdata,
 output wire [7:0] m_axis_tkeep,
 output wire m_axis_tvalid,m_axis_tlast,
 input wire m_axis_tready,
 output wire fault
);
 `include "profile.vh"
 `include "receiver_profile.vh"
 pmw_receiver_cdc #(.N(N),.SHIFT(SHIFT),.CHANNELS(CHANNELS),.IQ_CHANNELS(IQ_CHANNELS),
 .MASK(MASK),.DIGITAL_MASK(DIGITAL_MASK),.DIGITAL_IDS(DIGITAL_IDS)) receiver_inst(.*);
endmodule
