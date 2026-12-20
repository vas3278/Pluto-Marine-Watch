module tb_fft_write_router_parallel;
 localparam integer AW=7,DW=48;
 reg [3:0] valid;
 reg [7:0] banks;
 reg [4*AW-1:0] rows;
 reg [4*DW-1:0] data;
 wire [7:0] enables,alt_en;
 wire [8*AW-1:0] addresses,alt_addr;
 wire [8*DW-1:0] values,alt_values;
 wire conflict,alt_conflict;
 pmw_fft_write_router #(.AW(AW),.DW(DW)) baseline(.*);
 pmw_fft_write_router_parallel #(.AW(AW),.DW(DW)) candidate(
 .enables(alt_en),.addresses(alt_addr),.values(alt_values),.conflict(alt_conflict),.*);
 integer v,b,r,k,checks;
 initial begin
   checks=0;
   // Exhaust every valid mask and bank assignment, with all four-valued
   // row equivalence patterns, including triple and simultaneous collisions.
   for(v=0;v<16;v=v+1) for(b=0;b<256;b=b+1) for(r=0;r<256;r=r+1) begin
     valid=v[3:0];banks=b[7:0];
     for(k=0;k<4;k=k+1) begin
       rows[k*AW+:AW]=7'd5+((r>>(2*k))&3)*7'd37;
       data[k*DW+:DW]=(48'haec0d3900050>>k)^{b[7:0],r[7:0],k[31:0]};
     end
     #1;
     if({alt_en,alt_addr,alt_values,alt_conflict}!=={enables,addresses,values,conflict})
       $fatal(1,"router mismatch valid=%0d banks=%0d rows=%0d",v,b,r);
     checks=checks+1;
   end
   $display("PASS parallel FFT write router %0d exhaustive cases",checks);$finish;
 end
endmodule
