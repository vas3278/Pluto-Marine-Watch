// Compare runtime table FFT output against static-mask output, including stalls.
module tb_dynamic_fft_routes;
 parameter integer N=256;
 localparam integer W=$clog2(N);
 localparam integer ROUTES=N==512?36:3;
 function automatic integer test_position(input integer idx);
 begin test_position=N==512?(idx==35?N-1:2+idx*14):(idx==0?2:idx==1?17:N-1);end
 endfunction
 function automatic [N-1:0] test_mask;
 integer idx;
 begin test_mask=0;for(idx=0;idx<ROUTES;idx=idx+1) test_mask[test_position(idx)]=1;end
 endfunction
 localparam [N-1:0] TEST_MASK=test_mask();
 reg clk=0; always #5 clk=~clk;
 reg rst=1,load=0,start=0,ready=0;
 reg [W-1:0] phase_address=0;
 reg signed [47:0] sum_i=0,sum_q=0;
 reg [63:0] frame_start_index=0;
 wire busy_static,valid_static,done_static,error_static;
 wire busy_dynamic,valid_dynamic,done_dynamic,error_dynamic;
 wire [W-1:0] bin_static,bin_dynamic;
 wire signed [23:0] static_i,static_q,dynamic_i,dynamic_q;
 reg reset_all=1,receiver_stopped=1,stage_begin=0,stage_write=0,stage_commit=0;
 reg [W-1:0] stage_bin=0;
 reg stage_digital=0;
 reg [7:0] stage_count=ROUTES;
 wire active_valid,stage_busy,stage_error;
 wire [7:0] active_count,active_digital_count;
 wire [6:0] lookup_id,output_route_id;
 wire route_output_digital;
 wire [W-1:0] lookup_bin;
 wire lookup_digital,lookup_valid;
 pmw_route_bank #(.N(N)) routes(.clk(clk),.reset_all(reset_all),.receiver_stopped(receiver_stopped),
 .stage_begin(stage_begin),.stage_write(stage_write),.stage_commit(stage_commit),
 .stage_bin(stage_bin),.stage_digital(stage_digital),.stage_count(stage_count),
 .active_valid(active_valid),.stage_busy(stage_busy),.stage_error(stage_error),
 .active_count(active_count),.active_digital_count(active_digital_count),
 .lookup_id(lookup_id),.lookup_bin(lookup_bin),.lookup_digital(lookup_digital),.lookup_valid(lookup_valid),
 .readback_id(7'd0),.readback_bin(),.readback_digital(),.readback_valid());
 pmw_pfb_backend #(.N(N),.FAST(1),.BANKED(1),.MASK(TEST_MASK),.TWIDDLE_FILE("marine_twiddle.mem")) reference_inst(
 .clk(clk),.rst(rst),.load(load),.start(start),.phase_address(phase_address),.sum_i(sum_i),.sum_q(sum_q),
 .frame_start_index(frame_start_index),.ready(ready),.busy(busy_static),.valid(valid_static),
 .done(done_static),.error(error_static),.bin(bin_static),.out_i(static_i),.out_q(static_q),
 .route_count(8'd0),.route_lookup_id(),.route_lookup_bin({W{1'b0}}),.route_lookup_valid(1'b0),.route_lookup_digital(1'b0),.output_route_id(),.output_route_digital());
 pmw_pfb_backend #(.N(N),.FAST(1),.BANKED(1),.DYNAMIC_ROUTES(1),.TWIDDLE_FILE("marine_twiddle.mem")) dynamic_inst(
 .clk(clk),.rst(rst),.load(load),.start(start),.phase_address(phase_address),.sum_i(sum_i),.sum_q(sum_q),
 .frame_start_index(frame_start_index),.ready(ready),.busy(busy_dynamic),.valid(valid_dynamic),
 .done(done_dynamic),.error(error_dynamic),.bin(bin_dynamic),.out_i(dynamic_i),.out_q(dynamic_q),
 .route_count(active_count),.route_lookup_id(lookup_id),.route_lookup_bin(lookup_bin),.route_lookup_valid(lookup_valid),.route_lookup_digital(lookup_digital),
 .output_route_id(output_route_id),.output_route_digital(route_output_digital));
 integer sample_idx,cycle_idx=0,accepted=0,frame_idx,idx,reference_count=0,frame_cycles;
 reg [W+47:0] expected[0:4*ROUTES-1];
 reg held=0;
 reg [W+55:0] held_output;
 task put_route(input integer fft_position);
 begin @(negedge clk);stage_bin=fft_position;stage_digital=fft_position==test_position(1);stage_write=1;@(negedge clk);stage_write=0;end
 endtask
 always @(posedge clk) if(!rst) begin
 if(error_static||error_dynamic||stage_error) $fatal(1,"runtime route error");
 if(held&&(!valid_dynamic||{bin_dynamic,dynamic_i,dynamic_q,output_route_id,route_output_digital}!==held_output))
 $fatal(1,"unstable route under stall");
 held=valid_dynamic&&!ready;
 held_output={bin_dynamic,dynamic_i,dynamic_q,output_route_id,route_output_digital};
 if(valid_static&&ready) begin
 expected[reference_count]={bin_static,static_i,static_q};reference_count=reference_count+1;
 end
 if(valid_dynamic&&ready) begin
 if(accepted>=reference_count||{bin_dynamic,dynamic_i,dynamic_q}!==expected[accepted])
 $fatal(1,"route IQ/order mismatch");
 if(output_route_id!==(accepted%ROUTES)||route_output_digital!==(accepted%ROUTES==1))
 $fatal(1,"route ID/kind mismatched");
 accepted=accepted+1;
 end
 end
 initial begin
 repeat(3) @(negedge clk);reset_all=0;stage_begin=1;
 @(negedge clk);stage_begin=0;
 for(idx=0;idx<ROUTES;idx=idx+1) put_route(test_position(idx));
 @(negedge clk);stage_commit=1;@(negedge clk);stage_commit=0;
 if(!active_valid||stage_error) $fatal(1,"route setup");
 receiver_stopped=0;rst=0;
 for(frame_idx=0;frame_idx<4;frame_idx=frame_idx+1) begin
 frame_start_index=frame_idx*(N/2);
 for(sample_idx=0;sample_idx<N;sample_idx=sample_idx+1) begin
 load=1;phase_address=sample_idx;sum_i=(sample_idx*123-9000)*(frame_idx+1);sum_q=sample_idx*73-1000;
 @(negedge clk);
 end
 load=0;start=1;@(negedge clk);start=0;frame_cycles=N+1;
 while(!done_dynamic) begin
 ready=cycle_idx%5!=0;cycle_idx=cycle_idx+1;frame_cycles=frame_cycles+1;@(negedge clk);
 end
 if(frame_cycles>=2000) $fatal(1,"route frame missed deadline %0d",frame_cycles);
 $display("Route frame %0d: %0d clocks incl phase load and stalls",frame_idx,frame_cycles);
 @(negedge clk);
 end
 if(accepted!=4*ROUTES||reference_count!=accepted) $fatal(1,"route count");
 $display("PASS dynamic FFT route list equals static output under stalls N=%0d",N);$finish;
 end
 initial begin #200000;$fatal(1,"runtime route timeout");end
endmodule
