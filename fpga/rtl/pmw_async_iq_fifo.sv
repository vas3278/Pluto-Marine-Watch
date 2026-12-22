// Dual-clock FIFO. One shared asynchronous epoch reset; local synchronous release.
// A lost ADC sample invalidates the epoch. No automatic restart or silent drop.
module pmw_async_iq_fifo #(
 parameter integer ADDR_W=10,SHARED_ADC_RESET=0
)(
 input wire epoch_reset, adc_clk, core_clk,
 input wire shared_adc_reset,
 output wire adc_reset_local,
 input wire adc_enable, adc_valid,
 input wire [31:0] adc_iq,
 input wire core_ready,
 output wire adc_full, adc_armed,
 output reg adc_overflow,
 output wire core_fault,
 output reg core_valid,
 output reg [31:0] core_iq
);
 localparam integer DEPTH=1<<ADDR_W;
 (* ASYNC_REG="TRUE" *) reg [1:0] core_reset_pipe;
 generate if(SHARED_ADC_RESET) begin: shared_reset
   assign adc_reset_local=shared_adc_reset;
 end else begin: independent_reset
   (* ASYNC_REG="TRUE" *) reg [1:0] adc_reset_pipe;
   always @(posedge adc_clk or posedge epoch_reset)
     if(epoch_reset) adc_reset_pipe<=2'b11; else adc_reset_pipe<={adc_reset_pipe[0],1'b0};
   assign adc_reset_local=adc_reset_pipe[1];
 end endgenerate
 always @(posedge core_clk or posedge epoch_reset)
   if(epoch_reset) core_reset_pipe<=2'b11; else core_reset_pipe<={core_reset_pipe[0],1'b0};
 wire adc_reset=adc_reset_local, core_reset=core_reset_pipe[1];
 // Keep the synchronous dual-clock array in a physical block RAM.
 (* ram_style="block" *) reg [31:0] storage [0:DEPTH-1];
 reg [ADDR_W:0] wr_binary,wr_gray,rd_binary,rd_gray;
 (* ASYNC_REG="TRUE" *) reg [ADDR_W:0] rd_sync1,rd_sync2,wr_sync1,wr_sync2;
 (* ASYNC_REG="TRUE" *) reg [1:0] core_up_sync,adc_up_sync,overflow_sync;
 wire [ADDR_W:0] wr_plus=wr_binary+1'b1;
 wire [ADDR_W:0] rd_plus=rd_binary+1'b1;
 wire [ADDR_W:0] wr_plus_gray=(wr_plus>>1)^wr_plus;
 wire [ADDR_W:0] rd_plus_gray=(rd_plus>>1)^rd_plus;
 wire [ADDR_W:0] full_compare=rd_sync2 ^ ((1<<ADDR_W)|(1<<(ADDR_W-1)));
 assign adc_full=(wr_gray==full_compare);
 wire empty=(rd_gray==wr_sync2);
 assign adc_armed=!adc_reset && core_up_sync[1] && adc_enable && !adc_overflow;
 assign core_fault=overflow_sync[1];
 wire write_sample=adc_valid && adc_armed && !adc_full;
 wire read_sample=!core_reset && adc_up_sync[1] && !core_fault && !empty && (!core_valid || core_ready);

 always @(posedge adc_clk or posedge adc_reset)
   if(adc_reset) begin
     rd_sync1<=0;rd_sync2<=0;core_up_sync<=0;
     wr_binary<=0;wr_gray<=0;adc_overflow<=0;
   end else begin
     rd_sync1<=rd_gray;rd_sync2<=rd_sync1;
     core_up_sync<={core_up_sync[0],!core_reset};
     if(adc_armed && adc_valid && adc_full) adc_overflow<=1;
     if(write_sample) begin wr_binary<=wr_plus;wr_gray<=wr_plus_gray;end
   end
 always @(posedge adc_clk)
   if(write_sample) storage[wr_binary[ADDR_W-1:0]]<=adc_iq;

 always @(posedge core_clk or posedge core_reset)
   if(core_reset) begin
     wr_sync1<=0;wr_sync2<=0;adc_up_sync<=0;overflow_sync<=0;
     rd_binary<=0;rd_gray<=0;core_valid<=0;
   end else begin
     wr_sync1<=wr_gray;wr_sync2<=wr_sync1;
     adc_up_sync<={adc_up_sync[0],!adc_reset};
     overflow_sync<={overflow_sync[0],adc_overflow};
     if(core_fault) core_valid<=0;
     else if(read_sample) begin
       rd_binary<=rd_plus;rd_gray<=rd_plus_gray;core_valid<=1;
     end else if(core_ready) core_valid<=0;
   end
 // Synchronous RAM read, held under backpressure. No reset on memory or data.
 always @(posedge core_clk)
   if(read_sample) core_iq<=storage[rd_binary[ADDR_W-1:0]];
endmodule
