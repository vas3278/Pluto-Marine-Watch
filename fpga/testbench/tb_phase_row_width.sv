module tb_phase_row_width;
reg clk=0; always #5 clk=~clk;
reg rst=1; reg [8:0] read_cursor; reg [5:0] write_group;
reg [383:0] input_i,input_q;
reg [383:0] expected_i [0:63],expected_q [0:63];
integer grp,lane_id,phase_idx;
pmw_channelizer_stream #(.N(512),.DYNAMIC_ROUTES(1),
 .COEFF_FILE("marine.mem"),.TWIDDLE_FILE("marine_twiddle.mem")) dut(
 .clk(clk),.rst(rst),.write_valid(1'b0),.write_iq(32'b0),.ready(1'b0),
 .route_count(8'b0),.route_lookup_bin(9'b0),.route_lookup_valid(1'b0),.route_lookup_digital(1'b0));
initial begin
 force dut.fvalid=0;
 force dut.fdone=0;
 force dut.pending=0;
 force dut.loading=0;
 force dut.group_index=write_group;
 force dut.si=input_i;
 force dut.sq=input_q;
 @(negedge clk);rst=0; force dut.fvalid=1;
 for(grp=0;grp<64;grp=grp+1) begin
    write_group=grp;
    for(lane_id=0;lane_id<8;lane_id=lane_id+1) begin
      input_i[lane_id*48+:48]=48'sd17179869184-(grp*32+lane_id);
      input_q[lane_id*48+:48]= -48'sd17179344896+(grp*32+lane_id);
    end
    expected_i[grp]=input_i;expected_q[grp]=input_q;
    @(negedge clk);
 end
 force dut.fvalid=0;force dut.loading=1;force dut.cursor=read_cursor;
 for(phase_idx=0;phase_idx<512;phase_idx=phase_idx+1) begin
   read_cursor=phase_idx;
   @(negedge clk);
   if(!dut.load_valid || dut.load_address!=phase_idx ||
      dut.read_i!==expected_i[phase_idx/8][(phase_idx%8)*48+:48] ||
      dut.read_q!==expected_q[phase_idx/8][(phase_idx%8)*48+:48])
      $fatal(1,"phase pack/read mismatch at %0d",phase_idx);
 end
 $display("PASS packed row: all 512 addresses, signed extremal I/Q, one per cycle");
 $finish;
end
endmodule
