// Functional frame-level PFB backend. Not a real-time streaming implementation.
// Accepts FIR phase sums one at a time; frame_start_index must be aligned to N/2.
module pmw_pfb_backend #(
 parameter integer N=256,W=$clog2(N),SHIFT=8,FAST=0,BANKED=0,DYNAMIC_ROUTES=0,ROUTE_CAPACITY=96,
 parameter TWIDDLE_FILE="twiddle.mem",
 parameter [N-1:0] MASK={N{1'b1}}
)(
 input wire clk,rst,load,start,
 input wire [W-1:0] phase_address,
 input wire signed [47:0] sum_i,sum_q,
 input wire [63:0] frame_start_index,
 input wire ready,
 input wire [7:0] route_count,
 output wire [6:0] route_lookup_id,
 input wire [W-1:0] route_lookup_bin,
 input wire route_lookup_valid,route_lookup_digital,
 output wire [6:0] output_route_id,
 output reg output_route_digital,
 output wire busy,valid,
 output reg done,error,
 output wire [W-1:0] bin,
 output wire signed [23:0] out_i,out_q
);
 wire signed [23:0] scaled_i,scaled_q,raw_i,raw_q;
 wire sat_i,sat_q,fft_busy,fft_done;
 reg emitting,active,odd_frame;
 localparam integer REGISTER_ROUTE=DYNAMIC_ROUTES&&BANKED&&N==512;
 reg read_pending,lookup_pending;
 wire bank_error;
 reg [W-1:0] cursor;
 reg [6:0] route_cursor;
 wire route_last=({1'b0,route_cursor}+8'd1>=route_count);
 assign output_route_id=route_cursor;
 assign route_lookup_id=REGISTER_ROUTE?route_cursor:(!emitting)?7'd0:((valid&&ready&&!route_last)?route_cursor+7'd1:route_cursor);
 // Compile-time mask to linked list: output skips every unselected bin.
 function automatic [W:0] next_selected(input integer first);
 integer k;
 begin
 next_selected=N;
 for(k=N-1;k>=0;k=k-1) if(k>=first && MASK[k]) next_selected=k;
 end
 endfunction
 localparam [W:0] FIRST_BIN=next_selected(0);
 wire [W:0] next_bin;
 if(DYNAMIC_ROUTES) begin: runtime_table
 assign next_bin=route_last?N:{1'b0,route_lookup_bin};
 end else if(FAST) begin: selected_table
 wire [(W+1)*N-1:0] table_flat;
 genvar g;
 for(g=0;g<N;g=g+1) begin: entry
 assign table_flat[g*(W+1)+:(W+1)]=next_selected(g+1);
 end
 assign next_bin=table_flat[cursor*(W+1)+:(W+1)];
 end else begin: sequential_scan
 assign next_bin={1'b0,cursor}+1'b1;
 end
 wire accept_start=start&&!active&&!load&&((frame_start_index%(N/2))==0);
 wire fft_load,fft_start;
 wire [W-1:0] fft_load_address;
 generate if(REGISTER_ROUTE) begin: pipelined_phase_load
 // Input register separates the packed phase BRAM and lane mux from
 // rounding; the output register separates rounding from FFT RAM writes.
 (* keep="true" *) reg signed [47:0] input_i,input_q;
 (* keep="true" *) reg signed [23:0] output_i,output_q;
 wire signed [23:0] rounded_i,rounded_q;
 reg [W-1:0] address_in,address_out;
 reg load_in,load_out,start_in,start_out;
 pmw_phase_scale #(.SHIFT(SHIFT),.REDUCED_CARRY(1)) si(.value(input_i),.scaled(rounded_i),.saturated(sat_i));
 pmw_phase_scale #(.SHIFT(SHIFT),.REDUCED_CARRY(1)) sq(.value(input_q),.scaled(rounded_q),.saturated(sat_q));
 always @(posedge clk) begin
 if(rst) begin load_in<=0;load_out<=0;start_in<=0;start_out<=0;end
 else begin
 load_in<=load&&!active;load_out<=load_in;
 start_in<=accept_start;start_out<=start_in;
 if(load&&!active) begin input_i<=sum_i;input_q<=sum_q;address_in<=phase_address;end
 if(load_in) begin output_i<=rounded_i;output_q<=rounded_q;address_out<=address_in;end
 end
 end
 assign fft_load=load_out;assign fft_start=start_out;assign fft_load_address=address_out;
 assign scaled_i=output_i;assign scaled_q=output_q;
 end else begin: direct_phase_load
 pmw_phase_scale #(.SHIFT(SHIFT)) si(.value(sum_i),.scaled(scaled_i),.saturated(sat_i));
 pmw_phase_scale #(.SHIFT(SHIFT)) sq(.value(sum_q),.scaled(scaled_q),.saturated(sat_q));
 assign fft_load=load&&!active;assign fft_start=accept_start;assign fft_load_address=phase_address;
 end endgenerate
 // Prefetch next selected address on the same edge as the current handshake.
 wire advance=valid&&ready;
 wire [W-1:0] bank_read_address=REGISTER_ROUTE?cursor:advance&&next_bin!=N ? next_bin[W-1:0]:cursor;
 generate if(BANKED) begin: banked_fft
 pmw_fft_banked #(.N(N),.TIMING_PIPE(DYNAMIC_ROUTES),.TWIDDLE_FILE(TWIDDLE_FILE)) fft(
 .clk(clk),.rst(rst),.load(fft_load),.start(fft_start),
 .load_address(fft_load_address),.read_address(bank_read_address),.load_i(scaled_i),.load_q(scaled_q),
 .read_i(raw_i),.read_q(raw_q),.busy(fft_busy),.done(fft_done),.error(bank_error));
 end else if(FAST) begin: fast_fft
 assign bank_error=0;
 pmw_fft_pipeline #(.N(N),.LANES(N/256),.TWIDDLE_FILE(TWIDDLE_FILE)) fft(
 .clk(clk),.rst(rst),.load(fft_load),.start(fft_start),
 .load_address(fft_load_address),.read_address(cursor),.load_i(scaled_i),.load_q(scaled_q),
 .read_i(raw_i),.read_q(raw_q),.busy(fft_busy),.done(fft_done));
 end else begin: reference_fft
 assign bank_error=0;
 pmw_fft_core #(.N(N),.TWIDDLE_FILE(TWIDDLE_FILE)) fft(
 .clk(clk),.rst(rst),.load(fft_load),.start(fft_start),
 .load_address(fft_load_address),.read_address(cursor),.load_i(scaled_i),.load_q(scaled_q),
 .read_i(raw_i),.read_q(raw_q),.busy(fft_busy),.done(fft_done));
 end endgenerate
 assign busy=active;
 assign bin=cursor;
 assign valid=emitting&&(DYNAMIC_ROUTES||MASK[cursor])&&!read_pending&&(!REGISTER_ROUTE||!lookup_pending);
 wire negate=odd_frame&&cursor[0];
 function automatic signed [23:0] neg_sat(input signed [23:0] x);
 begin neg_sat=(x==24'sh800000)?24'sh7fffff:-x;end
 endfunction
 assign out_i=negate?neg_sat(raw_i):raw_i;
 assign out_q=negate?neg_sat(raw_q):raw_q;
 always @(posedge clk) begin
 if(rst) begin active<=0;emitting<=0;odd_frame<=0;cursor<=0;done<=0;error<=0;read_pending<=0;lookup_pending<=0;route_cursor<=0;output_route_digital<=0;end
 else begin
 done<=0;
 if(bank_error||(start&&!accept_start)||(load&&active)) error<=1;
 if(read_pending) read_pending<=0;
 if(accept_start) begin active<=1;odd_frame<=frame_start_index[W-1];end
 if(REGISTER_ROUTE) begin
 // Register route ID, then route RAM result, then wait for synchronous FFT read.
 // Once valid, cursor and the RAM output remain held until acceptance.
 if(fft_done) begin
 route_cursor<=0;
 if(route_count==0||route_count>ROUTE_CAPACITY) begin active<=0;done<=1;error<=1;end
 else begin emitting<=1;lookup_pending<=1;end
 end else if(lookup_pending) begin
 lookup_pending<=0;
 if(!route_lookup_valid) begin emitting<=0;active<=0;done<=1;error<=1;end
 else begin cursor<=route_lookup_bin;output_route_digital<=route_lookup_digital;read_pending<=1;end
 end else if(valid&&ready) begin
 if(route_last) begin emitting<=0;active<=0;done<=1;end
 else begin route_cursor<=route_cursor+1'b1;lookup_pending<=1;end
 end
 end else begin
 if(fft_done) begin
 if(DYNAMIC_ROUTES) begin
 route_cursor<=0;
 if(route_count==0||route_count>ROUTE_CAPACITY||!route_lookup_valid) begin active<=0;done<=1;error<=1;end
 else begin emitting<=1;cursor<=route_lookup_bin;output_route_digital<=route_lookup_digital;read_pending<=BANKED;end
 end else if(FAST && FIRST_BIN==N) begin active<=0;done<=1;end
 else begin emitting<=1;cursor<=FAST?FIRST_BIN[W-1:0]:{W{1'b0}};read_pending<=BANKED;end
 end
 if(emitting&&!read_pending&&(DYNAMIC_ROUTES?ready:(!MASK[cursor]||ready))) begin
 if(next_bin==N) begin emitting<=0;active<=0;done<=1;end
 else begin
 if(DYNAMIC_ROUTES) begin route_cursor<=route_cursor+1'b1;output_route_digital<=route_lookup_digital;if(!route_lookup_valid) error<=1;end
 cursor<=next_bin[W-1:0];end
 end
 end
 end
 end
endmodule
