// Continuous functional PFB prototype, with independent phase collection and FFT.
// No physical BRAM mapping or hardware timing claim. Output backpressure is bounded
// by the next frame deadline; a missed deadline sets sticky error.
module pmw_channelizer_stream #(
 parameter integer N=256,LANES=N/64,TAPS=16,SHIFT=8,W=$clog2(N),BANKED=1,
 parameter integer DYNAMIC_ROUTES=0,ROUTE_CAPACITY=96,
 parameter COEFF_FILE="fir.mem",TWIDDLE_FILE="twiddle.mem",
 parameter [N-1:0] MASK={N{1'b1}}
)(
 input wire clk,rst,write_valid,
 input wire [31:0] write_iq,
 input wire ready,
 input wire [7:0] route_count,
 output wire [6:0] route_lookup_id,output_route_id,
 input wire [W-1:0] route_lookup_bin,
 input wire route_lookup_valid,route_lookup_digital,
 output wire output_route_digital,
 output wire valid,
 output wire [W-1:0] bin,
 output wire signed [23:0] out_i,out_q,
 output reg [63:0] output_frame,
 output wire done,error
);
 wire overflow,fvalid,fdone,backend_busy,backend_error;
 wire [$clog2(N/LANES)-1:0] group_index;
 wire [LANES*48-1:0] si,sq;
 wire [63:0] frame_index;
 wire signed [47:0] read_i,read_q;
 wire [W-1:0] load_address;
 wire load_valid,transfer_pending;
 reg loading,launch,overlap,pending;
 reg [63:0] pending_frame;
 reg [W-1:0] cursor;
 pmw_fir_frontend #(.BINS(N),.LANES(LANES),.TAPS(TAPS),.COEFF_FILE(COEFF_FILE),.LOW_AREA(DYNAMIC_ROUTES)) fir(
 .clk(clk),.rst(rst),.write_valid(write_valid),.write_iq(write_iq),
 .overflow(overflow),.result_valid(fvalid),.result_group(group_index),
 .sums_i(si),.sums_q(sq),.frame_index(frame_index),.frame_done(fdone));
 pmw_pfb_backend #(.N(N),.SHIFT(SHIFT),.FAST(1),.BANKED(BANKED),.MASK(MASK),
 .DYNAMIC_ROUTES(DYNAMIC_ROUTES),.ROUTE_CAPACITY(ROUTE_CAPACITY),.TWIDDLE_FILE(TWIDDLE_FILE)) backend(
 .clk(clk),.rst(rst),.load(load_valid),.start(launch),.phase_address(load_address),
 .sum_i(read_i),.sum_q(read_q),.frame_start_index(output_frame),
 .ready(ready),.busy(backend_busy),.valid(valid),.done(done),.error(backend_error),
 .bin(bin),.out_i(out_i),.out_q(out_q),
 .route_count(route_count),.route_lookup_id(route_lookup_id),.route_lookup_bin(route_lookup_bin),
 .route_lookup_valid(route_lookup_valid),.route_lookup_digital(route_lookup_digital),
 .output_route_id(output_route_id),.output_route_digital(output_route_digital));
 assign error=overflow||overlap||backend_error;
 generate if(DYNAMIC_ROUTES) begin: banked_phases
 // All lanes are written together. One synchronous row fetch on lane
 // zero supplies each of the next LANES cycles, without narrow banks.
 // A signed 16x16 product is 32 bits; summing TAPS products
 // needs at most 32+ceil(log2(TAPS)). Standard's full-scale positive
 // bound includes +2^34, hence 36 bits, not 35. Keep the public
 // 48-bit arithmetic interface and only narrow memory storage.
 localparam integer LW=$clog2(LANES), ROWS=N/LANES;
 localparam integer SUM_W=(32+$clog2(TAPS)<48)?32+$clog2(TAPS):48;
 localparam integer ROW_W=2*SUM_W*LANES;
 wire [ROW_W-1:0] write_row;
 genvar lane_idx;
 for(lane_idx=0;lane_idx<LANES;lane_idx=lane_idx+1) begin: pack_lane
   assign write_row[lane_idx*SUM_W+:SUM_W]=si[lane_idx*48+:SUM_W];
   assign write_row[(LANES+lane_idx)*SUM_W+:SUM_W]=sq[lane_idx*48+:SUM_W];
 end
 (* ram_style="block" *) reg [ROW_W-1:0] phase_rows[0:ROWS-1];
 reg [ROW_W-1:0] row_data;
 reg read_valid;
 reg [W-1:0] read_address;
 always @(posedge clk) begin
   if(!rst&&fvalid&&!pending&&!loading)
     phase_rows[group_index]<=write_row;
   if(!rst&&loading&&cursor[LW-1:0]==0)
     row_data<=phase_rows[cursor[W-1:LW]];
 end
 always @(posedge clk) begin
   if(rst) begin read_valid<=0;read_address<=0;end
   else begin
     read_valid<=loading;
     if(loading) read_address<=cursor;
   end
 end
 assign load_valid=read_valid;
 assign transfer_pending=read_valid;
 assign load_address=read_address;
 assign read_i=$signed(row_data[read_address[LW-1:0]*SUM_W+:SUM_W]);
 assign read_q=$signed(row_data[LANES*SUM_W+read_address[LW-1:0]*SUM_W+:SUM_W]);
 end else begin: static_phases
 reg signed [47:0] pi[0:N-1],pq[0:N-1];
 integer l;
 always @(posedge clk)
   if(!rst&&fvalid&&!pending&&!loading)
     for(l=0;l<LANES;l=l+1) begin
       pi[group_index*LANES+l]<=si[l*48+:48];
       pq[group_index*LANES+l]<=sq[l*48+:48];
     end
 assign load_valid=loading;
 assign transfer_pending=1'b0;
 assign load_address=cursor;
 assign read_i=pi[cursor];
 assign read_q=pq[cursor];
 end endgenerate
 always @(posedge clk) begin
 if(rst) begin loading<=0;launch<=0;overlap<=0;pending<=0;cursor<=0;output_frame<=0;pending_frame<=0;end
 else begin
 launch<=0;
 if(fvalid&&(pending||loading)) overlap<=1;
 if(fdone) begin
 if(pending||loading) overlap<=1;
 else begin pending<=1;pending_frame<=frame_index;end
 end
 if(pending&&!backend_busy&&!loading&&!transfer_pending&&!launch) begin
 pending<=0;loading<=1;cursor<=0;output_frame<=pending_frame;
 end
 if(loading) begin
 if(cursor==N-1) begin loading<=0;if(!DYNAMIC_ROUTES) launch<=1;end
 else cursor<=cursor+1'b1;
 end
 if(DYNAMIC_ROUTES&&load_valid&&load_address==N-1) launch<=1;
 end
 end
endmodule
