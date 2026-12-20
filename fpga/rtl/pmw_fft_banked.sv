// Banked FFT: synchronous stage reads, pipelined butterflies, opposite-page writes.
// Final reads are synchronous: assert read_address one clock before consuming data.
module pmw_fft_banked #(
 parameter integer N=256,LANES=N/256,W=$clog2(N),AW=W-2,SW=$clog2(W+1),
 parameter TWIDDLE_FILE="twiddle.mem",
 parameter integer TIMING_PIPE=0
)(
 input wire clk,rst,load,start,
 input wire [W-1:0] load_address,read_address,
 input wire signed [23:0] load_i,load_q,
 output wire signed [23:0] read_i,read_q,
 output wire busy,done,
 output reg error
);
 wire valid;
 wire [LANES*W-1:0] aa,bb,tw;
 wire [SW-1:0] stage;
 reg v0,v1,v2;
 wire write_pending;
 wire port_read_valid,port_write_pending;
 if(TIMING_PIPE) begin: extra_validity
 reg [3:0] ext;
 always @(posedge clk)
 if(rst) ext<=0; else ext<={ext[2:0],v2};
 assign write_pending=|ext;
 end else begin: no_extra_validity
 assign write_pending=0;
 end
 wire read_page=busy?stage[0]: (done||finished ? (W%2):1'b1);
 reg finished;
 wire [SW-1:0] next_stage=(stage==W-1)?stage:stage+1'b1;
 localparam [SW-1:0] rd_stage=W-1;
 wire [W-1:0] rev;
 genvar l,z;
 for(z=0;z<W;z=z+1) begin: reverse
 assign rev[z]=load_address[W-1-z];
 end
 pmw_fft_schedule #(.N(N),.LANES(LANES)) scheduler(
 .clk(clk),.rst(rst),.start(start),.ready(1'b1),.drained(!v0&&!v1&&!v2&&!write_pending&&!port_read_valid&&!port_write_pending),
 .busy(busy),.done(done),.valid(valid),.stage(stage),.addr_a(aa),.addr_b(bb),.twiddle(tw));
 reg [35:0] rom[0:N/2-1];
 initial $readmemh(TWIDDLE_FILE,rom);
 wire [1:0] read_bank,load_bank;
 wire [AW-1:0] read_row,load_row;
 pmw_fft_bank_address #(.W(W)) rb(.address(read_address),.stage(rd_stage),.bank(read_bank),.row(read_row));
 pmw_fft_bank_address #(.W(W)) lb(.address(rev),.stage({SW{1'b0}}),.bank(load_bank),.row(load_row));
 reg [1:0] read_bank_d;
 wire [4*48-1:0] bank_data;
 assign {read_q,read_i}=bank_data[read_bank_d*48+:48];
 wire [7:0] operand_banks,write_banks;
 wire [4*AW-1:0] operand_rows,write_rows;
 wire [4*48-1:0] write_data;
 wire [3:0] write_valid;
 for(l=0;l<LANES;l=l+1) begin: lane
 wire [W-1:0] a=aa[l*W+:W],b=bb[l*W+:W],t=tw[l*W+:W];
 wire [1:0] ba,bbank;
 wire [AW-1:0] ra,rbrow;
 pmw_fft_bank_address #(.W(W)) ma(.address(a),.stage(stage),.bank(ba),.row(ra));
 pmw_fft_bank_address #(.W(W)) mb(.address(b),.stage(stage),.bank(bbank),.row(rbrow));
 assign operand_banks[4*l+:4]={bbank,ba};
 assign operand_rows[2*l*AW+:2*AW]={rbrow,ra};
 reg [1:0] ba0,bb0;
 reg [35:0] coeff;
 if(TIMING_PIPE) begin: operand_port_tags
 reg [1:0] ba_p,bb_p;
 reg [W-1:0] a_p,b_p;
 reg [SW-1:0] target_stage_p;
 reg [35:0] coeff_p;
 // Decode on the registered operand request, not the butterfly output.
 // Capture the stage with the issued addresses, including the first
 // request of a new stage and the final-stage clamp.
 wire [1:0] target_bank_a,target_bank_b;
 wire [AW-1:0] target_row_a,target_row_b;
 reg [W-1:0] tag_a[0:6],tag_b[0:6];
 integer j;
 pmw_fft_bank_address #(.W(W)) wa(.address(a_p),.stage(target_stage_p),
 .bank(target_bank_a),.row(target_row_a));
 pmw_fft_bank_address #(.W(W)) wb(.address(b_p),.stage(target_stage_p),
 .bank(target_bank_b),.row(target_row_b));
 always @(posedge clk) begin
   if(valid) begin
     ba_p<=ba;bb_p<=bbank;coeff_p<=rom[t];a_p<=a;b_p<=b;target_stage_p<=next_stage;
   end
   if(port_read_valid) begin
     ba0<=ba_p;bb0<=bb_p;coeff<=coeff_p;
     tag_a[0]<={target_bank_a,target_row_a};
     tag_b[0]<={target_bank_b,target_row_b};
   end
   // The decoded bank/row pair follows the existing butterfly valid
   // pipeline; bubble payloads are ignored by write_valid.
   for(j=1;j<7;j=j+1) begin tag_a[j]<=tag_a[j-1];tag_b[j]<=tag_b[j-1];end
 end
 assign {write_banks[4*l+:2],write_rows[2*l*AW+:AW]}=tag_a[6];
 assign {write_banks[4*l+2+:2],write_rows[(2*l+1)*AW+:AW]}=tag_b[6];
 end else begin: direct_operand_tags
 reg [W-1:0] a0,b0,a1,b1,a2,b2;
 always @(posedge clk) begin
 if(valid) begin ba0<=ba;bb0<=bbank;coeff<=rom[t];a0<=a;b0<=b;end
 if(v0) begin a1<=a0;b1<=b0;end
 if(v1) begin a2<=a1;b2<=b1;end
 end
 pmw_fft_bank_address #(.W(W)) wa(.address(a2),.stage(next_stage),
 .bank(write_banks[4*l+:2]),.row(write_rows[2*l*AW+:AW]));
 pmw_fft_bank_address #(.W(W)) wb(.address(b2),.stage(next_stage),
 .bank(write_banks[4*l+2+:2]),.row(write_rows[(2*l+1)*AW+:AW]));
 end
 wire [47:0] av=bank_data[ba0*48+:48],bv=bank_data[bb0*48+:48];
 wire signed [23:0] yr0,yi0,yr1,yi1;
 wire ov;
 wire [2:0] sat;
 pmw_fft_butterfly #(.TIMING_PIPE(TIMING_PIPE)) butterfly(.clk(clk),.rst(rst),.in_valid(v0),
 .ar(av[23:0]),.ai(av[47:24]),.br(bv[23:0]),.bi(bv[47:24]),
 .wr(coeff[35:18]),.wi(coeff[17:0]),.out_valid(ov),
 .y0r(yr0),.y0i(yi0),.y1r(yr1),.y1i(yi1),.saturation_count(sat));
 assign write_valid[2*l+:2]={2{ov}};
 assign write_data[2*l*48+:96]={yi1,yr1,yi0,yr0};
 end
 if(LANES==1) begin: unused_lanes
 assign operand_banks[7:4]=0;assign operand_rows[4*AW-1:2*AW]=0;
 assign write_banks[7:4]=0;assign write_rows[4*AW-1:2*AW]=0;
 assign write_valid[3:2]=0;assign write_data[191:96]=0;
 end
 reg [3:0] ren;
 reg [4*AW-1:0] rrows;
 reg read_conflict;
 integer k,bidx;
 always @* begin
 ren=0;rrows=0;read_conflict=0;bidx=0;
 if(valid) begin
 for(k=0;k<2*LANES;k=k+1) begin
 bidx=operand_banks[k*2+:2];
 if(ren[bidx]) read_conflict=1;
 ren[bidx]=1;rrows[bidx*AW+:AW]=operand_rows[k*AW+:AW];
 end
 end else if(!busy&&!load) begin
 ren[read_bank]=1;rrows[read_bank*AW+:AW]=read_row;
 end
 end
 wire [7:0] wen;
 wire [8*AW-1:0] wrows;
 wire [8*48-1:0] wdata;
 wire conflict;
 wire [3:0] route_valid=(!busy&&load)?4'b0001:write_valid;
 wire [7:0] route_banks=(!busy&&load)?{6'b0,load_bank}:write_banks;
 wire [4*AW-1:0] route_rows=(!busy&&load)?{{3*AW{1'b0}},load_row}:write_rows;
 wire [191:0] route_data=(!busy&&load)?{144'b0,load_q,load_i}:write_data;
 if(TIMING_PIPE) begin: parallel_write_ports
 // Idle loads already use a dedicated port path; don't feed them through the working selector.
 pmw_fft_write_router_parallel #(.AW(AW)) router(.valid(write_valid),.banks(write_banks),
 .rows(write_rows),.data(write_data),.enables(wen),.addresses(wrows),.values(wdata),.conflict(conflict));
 end else begin: direct_write_selector
 pmw_fft_write_router #(.AW(AW)) router(.valid(route_valid),.banks(route_banks),
 .rows(route_rows),.data(route_data),.enables(wen),.addresses(wrows),.values(wdata),.conflict(conflict));
 end
 wire [3:0] ram_ren;
 wire [7:0] ram_wen;
 wire [4*AW-1:0] ram_rrows;
 wire [8*AW-1:0] ram_wrows;
 wire [383:0] ram_wdata;
 wire ram_page;
 if(TIMING_PIPE) begin: registered_bank_ports
   reg [3:0] ren_p;
   reg [7:0] wen_p;
   reg [4*AW-1:0] rrows_p;
   reg [8*AW-1:0] wrows_p;
   reg [383:0] wdata_p;
   reg valid_p,page_p;
   always @(posedge clk) begin
     if(rst||!busy) begin valid_p<=0;ren_p<=0;wen_p<=0;end
     else begin valid_p<=valid;ren_p<=ren;wen_p<=wen;end
     if(busy) begin
       page_p<=stage[0];rrows_p<=rrows;wrows_p<=wrows;wdata_p<=wdata;
     end
   end
   assign port_read_valid=valid_p;
   assign port_write_pending=|wen_p;
   // Direct idle reads and loads preserve their previous public latency.
   // Scheduler may only switch the stage/page once the last write drains.
   genvar p;
   for(p=0;p<4;p=p+1) begin: ports
     assign ram_ren[p]=busy?ren_p[p]:(!load&&read_bank==p);
     assign ram_rrows[p*AW+:AW]=busy?rrows_p[p*AW+:AW]:read_row;
     assign ram_wen[2*p]=busy?wen_p[2*p]:(load&&load_bank==p);
     assign ram_wen[2*p+1]=busy&&wen_p[2*p+1];
     assign ram_wrows[2*p*AW+:2*AW]=busy?wrows_p[2*p*AW+:2*AW]:{ {AW{1'b0}},load_row};
     assign ram_wdata[2*p*48+:96]=busy?wdata_p[2*p*48+:96]:{48'b0,load_q,load_i};
   end
   assign ram_page=busy?page_p:((!busy&&load)?1'b1:read_page);
 end else begin: direct_bank_ports
   assign port_read_valid=0;
   assign port_write_pending=0;
   assign ram_ren=ren;assign ram_wen=wen;assign ram_rrows=rrows;
   assign ram_wrows=wrows;assign ram_wdata=wdata;
   assign ram_page=(!busy&&load)?1'b1:read_page;
 end
 pmw_fft_banked_storage #(.AW(AW)) storage(.clk(clk),.rst(rst),
 .read_page(ram_page),.read_enable(ram_ren),.read_rows(ram_rrows),
 .read_data(bank_data),.write_enable(ram_wen),.write_rows(ram_wrows),.write_data(ram_wdata));
 always @(posedge clk) begin
 if(rst) begin v0<=0;v1<=0;v2<=0;finished<=0;error<=0;read_bank_d<=0;end
 else begin
 v0<=TIMING_PIPE?port_read_valid:valid;v1<=v0;v2<=v1;
 if(start) finished<=0;
 if(done) finished<=1;
 if(!busy&&!load) read_bank_d<=read_bank;
 if(conflict||read_conflict||(busy&&load)) error<=1;
 end
 end
endmodule
