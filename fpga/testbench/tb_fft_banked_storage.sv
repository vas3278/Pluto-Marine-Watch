module tb_fft_banked_storage;
 localparam AW=6,DW=48;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,read_page=0;
 reg [3:0] read_enable=0;
 reg [4*AW-1:0] read_rows=0;
 wire [4*DW-1:0] read_data;
 reg [7:0] write_enable=0;
 reg [8*AW-1:0] write_rows=0;
 reg [8*DW-1:0] write_data=0;
 pmw_fft_banked_storage #(.AW(AW)) dut(.*);
 integer page,row,b;
 initial begin
 repeat(2) @(negedge clk);rst=0;
 for(page=0;page<2;page=page+1) begin
 read_page=page;write_enable=255;
 for(row=0;row<64;row=row+2) begin
 for(b=0;b<8;b=b+1) begin
 write_rows[b*AW+:AW]=row+(b%2);
 write_data[b*DW+:DW]=10000*page+100*(b/2)+row+(b%2);
 end
 @(negedge clk);
 end
 write_enable=0;read_page=1-page;read_enable=15;
 for(row=0;row<64;row=row+1) begin
 for(b=0;b<4;b=b+1) read_rows[b*AW+:AW]=row;
 @(negedge clk);
 for(b=0;b<4;b=b+1)
 if(read_data[b*DW+:DW]!==10000*page+100*b+row) $fatal(1,"storage mismatch");
 end
 read_enable=0;
 end
 $display("PASS ping-pong FFT storage");$finish;
 end
endmodule
