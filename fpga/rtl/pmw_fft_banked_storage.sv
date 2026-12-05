// Ping-pong banked FFT storage. Four true dual-port RAMs per page.
// Reads use port A, writes to the opposite page use both ports.
// Bank and row mapping is supplied by the stage address generators.
module pmw_fft_banked_storage #(
 parameter integer AW=7,DW=48
)(
 input wire clk,rst,read_page,
 input wire [3:0] read_enable,
 input wire [4*AW-1:0] read_rows,
 output wire [4*DW-1:0] read_data,
 input wire [7:0] write_enable,
 input wire [8*AW-1:0] write_rows,
 input wire [8*DW-1:0] write_data
);
 genvar p,b;
 generate for(p=0;p<2;p=p+1) begin: page
 for(b=0;b<4;b=b+1) begin: bank
 wire reading=(read_page==p);
 wire [DW-1:0] qa,qb;
 pmw_fft_ram #(.AW(AW),.DW(DW)) ram(
 .clk(clk),
 .en_a(!rst&&(reading?read_enable[b]:write_enable[2*b])),
 .we_a(!reading),
 .addr_a(reading?read_rows[b*AW+:AW]:write_rows[2*b*AW+:AW]),
 .din_a(write_data[2*b*DW+:DW]),.dout_a(qa),
 .en_b(!rst&&!reading&&write_enable[2*b+1]),.we_b(1'b1),
 .addr_b(write_rows[(2*b+1)*AW+:AW]),
 .din_b(write_data[(2*b+1)*DW+:DW]),.dout_b(qb));
 end end endgenerate
 generate for(b=0;b<4;b=b+1) begin: result_bank
 assign read_data[b*DW+:DW]=read_page?page[1].bank[b].qa:page[0].bank[b].qa;
 end endgenerate
endmodule
