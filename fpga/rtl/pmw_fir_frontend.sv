// Pipelined FIR frontend: independent read issue and MAC consume counters.
module pmw_fir_frontend #(
    parameter integer BINS=256, LANES=4, TAPS=16,
    parameter integer DEPTH=2*BINS*TAPS,
    parameter integer AW=$clog2(DEPTH),
    parameter integer OW=$clog2(BINS*TAPS),
    parameter integer GW=$clog2(BINS/LANES),
    parameter COEFF_FILE="fir.mem",
    parameter integer LOW_AREA=0
)(
    input wire clk,rst,write_valid,
    input wire [31:0] write_iq,
    output wire overflow,
    output wire result_valid,
    output wire [GW-1:0] result_group,
    output wire [LANES*48-1:0] sums_i,sums_q,
    output wire [63:0] frame_index,
    output wire frame_done
);
    wire start,busy,request,read_result;
    wire [AW-1:0] frame_base,write_pointer;
    wire [LANES*OW-1:0] offsets;
    wire [LANES*16-1:0] samples_i,samples_q,coefficients;
    localparam integer GROUPS=BINS/LANES;
    reg issuing;
    reg [GW-1:0] issue_group;
    reg [$clog2(TAPS)-1:0] issue_tap;
    wire issue=issuing && !overflow;
    wire [OW-1:0] issue_offset=issue_tap*BINS+issue_group*LANES;
    wire [AW-1:0] read_base=frame_base+issue_offset;
    always @(posedge clk) begin
        if(rst) begin issuing<=0;issue_group<=0;issue_tap<=0;end
        else if(overflow) issuing<=0;
        else if(start) begin issuing<=1;issue_group<=0;issue_tap<=0;end
        else if(issue) begin
            if(issue_tap==TAPS-1) begin
                issue_tap<=0;
                if(issue_group==GROUPS-1) issuing<=0;
                else issue_group<=issue_group+1'b1;
            end else issue_tap<=issue_tap+1'b1;
        end
    end
    pmw_frame_control #(.TAPS(BINS*TAPS),.HOP(BINS/2),.DEPTH(DEPTH)) control(
        .clk(clk),.rst(rst),.write_valid(write_valid),.worker_busy(busy),
        .start(start),.frame_base(frame_base),.frame_index(frame_index),.overflow(overflow));
    pmw_iq_ring #(.DEPTH(DEPTH),.LANES(LANES)) ring(
        .clk(clk),.rst(rst),.write_valid(write_valid),.write_iq(write_iq),
        .read_valid(issue),.read_base(read_base),.write_pointer(write_pointer),
        .result_valid(read_result),.samples_i(samples_i),.samples_q(samples_q));
    genvar l;
    generate if(LOW_AREA && BINS==512 && LANES==8 && TAPS==16) begin: packed_coefficients
        // At every issue the eight lanes occupy one aligned tap/group row.
        // Match the IQ RAM's synchronous read; no extra worker cycles.
        (* rom_style="block" *) reg [127:0] coeff_rows[0:1023];
        reg [127:0] coeff_read;
        wire [9:0] coeff_row_address={issue_tap,issue_group};
        if(COEFF_FILE=="fir.mem") begin: canonical_coefficients
            initial $readmemh("fir_groups.mem",coeff_rows);
        end else begin: custom_coefficients
            initial begin: pack_coefficients
                reg [15:0] scalar_coefficients[0:8191];
                integer row_idx, lane_idx;
                $readmemh(COEFF_FILE,scalar_coefficients);
                for(row_idx=0;row_idx<1024;row_idx=row_idx+1)
                    for(lane_idx=0;lane_idx<8;lane_idx=lane_idx+1)
                        coeff_rows[row_idx][16*lane_idx+:16]=scalar_coefficients[8*row_idx+lane_idx];
            end
        end
        always @(posedge clk) if(issue) coeff_read<=coeff_rows[coeff_row_address];
        assign coefficients=coeff_read;
    end else begin: scalar_coefficients
        reg [15:0] rom [0:BINS*TAPS-1];
        initial $readmemh(COEFF_FILE,rom);
        for(l=0;l<LANES;l=l+1) begin: coeff
            reg [15:0] value;
            always @(posedge clk) if(issue) value<=rom[issue_offset+l];
            assign coefficients[l*16+:16]=value;
        end
    end endgenerate
    wire raw_valid,raw_done;
    assign result_valid=raw_valid && !overflow;
    assign frame_done=raw_done && !overflow;
    pmw_parallel_fir #(.BINS(BINS),.LANES(LANES),.TAPS(TAPS),.LOW_AREA(LOW_AREA)) fir(
        .clk(clk),.rst(rst),.start(start),.ready(read_result && !overflow),
        .samples_i(samples_i),.samples_q(samples_q),.coefficients(coefficients),
        .offsets(offsets),.busy(busy),.done(raw_done),.request(request),
        .sums_i(sums_i),.sums_q(sums_q),.result_valid(raw_valid),.result_group(result_group));
endmodule
