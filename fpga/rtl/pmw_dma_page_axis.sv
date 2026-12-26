// Fixed 8192-byte DMA pages; the PMW2 byte stream can cross page boundaries.
// Header: magic PMD1, version 1, reserved zero. Word 1: page sequence.
// Trailer: sticky upstream fault in bit 0, all other bits zero.
// 1021 payload words per 1024-word page. No idle padding: continuous input required.
// Core/driver must reset together; incomplete final page is not delivered.
module pmw_dma_page_axis #(
 parameter integer PAGE_WORDS=1024,CW=$clog2(PAGE_WORDS)
)(
 input wire clk,rst,core_fault,
 input wire [63:0] s_axis_tdata,
 input wire s_axis_tvalid,s_axis_tlast,
 output wire s_axis_tready,
 output wire [63:0] m_axis_tdata,
 output wire m_axis_tvalid,m_axis_tlast,
 output wire [7:0] m_axis_tkeep,
 input wire m_axis_tready,
 output reg sticky_fault
);
 reg [CW-1:0] word_count;
 reg [63:0] page_seq;
 reg page_fault;
 wire header_slot=word_count==0||word_count==1;
 wire trailer_slot=word_count==PAGE_WORDS-1;
 wire payload_slot=!header_slot&&!trailer_slot;
 // Latch the trailer status when entering the trailer, not while stalled.
 assign m_axis_tdata=word_count==0?64'h0000000131444d50:
                     word_count==1?page_seq:
                     trailer_slot?{63'd0,page_fault}:s_axis_tdata;
 // The DMA can already be ready when START releases the epoch request.
 // The local reset synchronizer releases two clk edges later. Do not expose
 // the reset-held first header (or accept upstream data) until reset releases.
 assign m_axis_tvalid=!rst&&(header_slot||trailer_slot||s_axis_tvalid);
 assign s_axis_tready=!rst&&payload_slot&&m_axis_tready;
 assign m_axis_tlast=!rst&&trailer_slot;
 assign m_axis_tkeep=8'hff;
 always @(posedge clk) begin
 if(rst) begin
 word_count<=0;page_seq<=0;sticky_fault<=0;page_fault<=0;
 end else begin
 if(core_fault) sticky_fault<=1;
 if(m_axis_tvalid&&m_axis_tready) begin
 if(word_count==PAGE_WORDS-2) page_fault<=sticky_fault||core_fault;
 if(trailer_slot) begin word_count<=0;page_seq<=page_seq+1'b1;end
 else word_count<=word_count+1'b1;
 end
 end
 end
endmodule
