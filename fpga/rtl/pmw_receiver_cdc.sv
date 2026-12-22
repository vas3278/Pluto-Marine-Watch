// Board-independent ADC clock wrapper. Acquisition enable is in ADC domain.
// Keep enable asserted throughout an epoch; reset both domains to stop/restart.
// Fault is exported independently of DMA, which may have no complete page.
module pmw_receiver_cdc #(
 parameter integer N=512,SHIFT=8,CHANNELS=93,IQ_CHANNELS=3,PAGE_WORDS=1024,FIFO_AW=10,
 parameter integer DYNAMIC_ROUTES=0,SHARED_ADC_RESET=0,
 parameter [N-1:0] MASK=0,DIGITAL_MASK=0,
 parameter [CHANNELS-1:0] DIGITAL_IDS=0,
 parameter COEFF_FILE="fir.mem",TWIDDLE_FILE="twiddle.mem",AUDIO_FILE="audio.mem"
)(
 input wire epoch_reset,adc_clk,clk,adc_enable,adc_valid,
 input wire [31:0] adc_iq,
 input wire [7:0] route_count,
 output wire [6:0] route_lookup_id,
 input wire [$clog2(N)-1:0] route_lookup_bin,
 input wire route_lookup_valid,route_lookup_digital,
 output wire adc_armed,adc_full,adc_overflow,
 output wire [63:0] m_axis_tdata,
 output wire [7:0] m_axis_tkeep,
 output wire m_axis_tvalid,m_axis_tlast,
 input wire m_axis_tready,
 output wire fault
);
 (* ASYNC_REG="TRUE" *) reg [1:0] reset_pipe;
 always @(posedge clk or posedge epoch_reset)
   if(epoch_reset) reset_pipe<=2'b11; else reset_pipe<={reset_pipe[0],1'b0};
 wire rst=reset_pipe[1];
 wire adc_reset_local;
 wire cdc_fault,core_valid,receiver_fault;
 wire [31:0] core_iq;
 reg epoch_failed;
 always @(posedge clk) begin
   if(rst) epoch_failed<=0;
   else if(cdc_fault||receiver_fault) epoch_failed<=1;
 end
 assign fault=epoch_failed||cdc_fault||receiver_fault;
 // Return the independent core fault to the ADC domain. A fault terminates
 // acquisition, not an ordinary flow-control pause.
 (* ASYNC_REG="TRUE" *) reg [1:0] fault_sync;
 always @(posedge adc_clk or posedge adc_reset_local)
   if(adc_reset_local) fault_sync<=0; else fault_sync<={fault_sync[0],epoch_failed};
 pmw_async_iq_fifo #(.ADDR_W(FIFO_AW),.SHARED_ADC_RESET(SHARED_ADC_RESET)) fifo_inst(
 .epoch_reset(epoch_reset),.adc_clk(adc_clk),.core_clk(clk),
 .shared_adc_reset(!adc_enable),.adc_reset_local(adc_reset_local),
 .adc_enable(adc_enable&&!fault_sync[1]),.adc_valid(adc_valid),.adc_iq(adc_iq),
 .core_ready(!rst&&!fault),.adc_full(adc_full),.adc_armed(adc_armed),
 .adc_overflow(adc_overflow),.core_fault(cdc_fault),.core_valid(core_valid),.core_iq(core_iq));
 pmw_receiver_dma #(.N(N),.SHIFT(SHIFT),.CHANNELS(CHANNELS),.IQ_CHANNELS(IQ_CHANNELS),
 .PAGE_WORDS(PAGE_WORDS),.MASK(MASK),.DIGITAL_MASK(DIGITAL_MASK),.DIGITAL_IDS(DIGITAL_IDS),.DYNAMIC_ROUTES(DYNAMIC_ROUTES),
 .COEFF_FILE(COEFF_FILE),.TWIDDLE_FILE(TWIDDLE_FILE),.AUDIO_FILE(AUDIO_FILE)) receiver_inst(
 .clk(clk),.rst(rst),.adc_valid(core_valid&&!fault&&!rst),.adc_iq(core_iq),
 .route_count(route_count),.route_lookup_id(route_lookup_id),.route_lookup_bin(route_lookup_bin),
 .route_lookup_valid(route_lookup_valid),.route_lookup_digital(route_lookup_digital),
 .input_fault(cdc_fault||epoch_failed),.m_axis_tdata(m_axis_tdata),.m_axis_tkeep(m_axis_tkeep),
 .m_axis_tvalid(m_axis_tvalid),.m_axis_tlast(m_axis_tlast),.m_axis_tready(m_axis_tready),.fault(receiver_fault));
endmodule
