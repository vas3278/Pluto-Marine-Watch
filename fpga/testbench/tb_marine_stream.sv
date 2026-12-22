// Sustained input at exact marine sample rates with a fractional clock enable.
module tb_marine_stream;
 parameter N=256;
 localparam W=$clog2(N), FRAMES=40, SAMPLES=16*N+(FRAMES-1)*(N/2);
 reg clk=0;always #5 clk=~clk;
 reg rst=1,write_valid=0,ready=0;
 reg [31:0] write_iq;
 wire valid,done,error;
 wire [W-1:0] bin;
 wire signed [23:0] out_i,out_q;
 wire [63:0] output_frame;
 `include "marine_params.vh"
 pmw_channelizer_stream #(.N(N),.SHIFT(PHASE_SHIFT),.MASK(MARINE_MASK),
 .COEFF_FILE("marine.mem"),.TWIDDLE_FILE("marine_twiddle.mem")) dut(
 .route_count(8'd0),.route_lookup_id(),.route_lookup_bin({W{1'b0}}),
 .route_lookup_valid(1'b0),.route_lookup_digital(1'b0),.output_route_id(),.output_route_digital(),.*);
 integer fi,fo,rc,i,q,eb,ei,eq,ef,cycles,acc,sent,received,completed;
 integer last_done,max_interval;
 initial begin
 fi=$fopen("stream_iq.txt","r");fo=$fopen("stream_expected.txt","r");
 if(!fi||!fo) $fatal(1,"missing vectors");
 repeat(2) @(negedge clk);rst=0;
 acc=0;sent=0;received=0;completed=0;last_done=0;max_interval=0;cycles=0;
 while(completed<FRAMES) begin
 write_valid=0;
 acc=acc+N;
 if(acc>=4000) begin
 acc=acc-4000;
 if(sent<SAMPLES) begin
 rc=$fscanf(fi,"%d %d",i,q);if(rc!=2) $fatal(1,"input");
 write_valid=1;write_iq={q[15:0],i[15:0]};sent=sent+1;
 end
 end
 ready=(cycles%5!=0);
 #1;
 if(error) $fatal(1,"stream overrun N=%0d cycle=%0d",N,cycles);
 if(valid&&ready) begin
 rc=$fscanf(fo,"%d %d %d %d",ef,eb,ei,eq);
 if(rc!=4||output_frame!=ef||bin!=eb||out_i!==ei||out_q!==eq)
 $fatal(1,"stream mismatch frame=%0d bin=%0d",output_frame,bin);
 received=received+1;
 end
 if(done) begin
 if(received!=(completed+1)*MARINE_COUNT) $fatal(1,"frame count");
 if(completed>0&&cycles-last_done>max_interval) max_interval=cycles-last_done;
 last_done=cycles;completed=completed+1;
 end
 @(negedge clk);cycles=cycles+1;
 if(cycles>180000) $fatal(1,"timeout");
 end
 if(sent!=SAMPLES||received!=FRAMES*MARINE_COUNT||error) $fatal(1,"total count");
 $display("PASS continuous marine N=%0d frames=%0d outputs=%0d max_interval=%0d",N,completed,received,max_interval);
 $finish;
 end
endmodule
