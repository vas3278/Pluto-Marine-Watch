// Parallel phase groups. External memory supplies one sample/coefficient per lane.
module pmw_parallel_fir #(
    parameter integer BINS=256, LANES=4, TAPS=16,
    parameter integer AW=$clog2(BINS*TAPS),
    parameter integer GW=$clog2(BINS/LANES),
    parameter integer TW=$clog2(TAPS), LOW_AREA=0
)(
    input wire clk,rst,start,ready,
    input wire [LANES*16-1:0] samples_i,samples_q,coefficients,
    output wire [LANES*AW-1:0] offsets,
    output reg busy,done,
    output wire request,
    output wire [LANES*48-1:0] sums_i,sums_q,
    output wire result_valid,
    output reg [GW-1:0] result_group
);
    reg [GW-1:0] group_index;
    reg [TW-1:0] tap;
    wire accept=busy && ready;
    wire [LANES-1:0] valid_lanes;
    assign request=busy;
    assign result_valid=&valid_lanes;
    genvar l;
    generate for(l=0;l<LANES;l=l+1) begin: lane
        assign offsets[l*AW+:AW]=tap*BINS+group_index*LANES+l;
        if (LOW_AREA) begin: stream_mac
            pmw_fir_mac_stream #(.TAPS(TAPS)) mac(.clk(clk),.rst(rst),.in_valid(accept),
                .first(tap==0),.last(tap==TAPS-1),
                .sample_i(samples_i[l*16+:16]),.sample_q(samples_q[l*16+:16]),
                .coefficient(coefficients[l*16+:16]),.out_valid(valid_lanes[l]),
                .sum_i(sums_i[l*48+:48]),.sum_q(sums_q[l*48+:48]));
        end else begin: held_mac
            pmw_fir_mac mac(.clk(clk),.rst(rst),.in_valid(accept),
                .first(tap==0),.last(tap==TAPS-1),
                .sample_i(samples_i[l*16+:16]),.sample_q(samples_q[l*16+:16]),
                .coefficient(coefficients[l*16+:16]),.out_valid(valid_lanes[l]),
                .sum_i(sums_i[l*48+:48]),.sum_q(sums_q[l*48+:48]));
        end
    end endgenerate
    always @(posedge clk) begin
        if(rst) begin
            busy<=0;done<=0;group_index<=0;tap<=0;result_group<=0;
        end else begin
            done<=0;
            if(!busy && start) begin
                busy<=1;group_index<=0;tap<=0;
            end else if(accept) begin
                if(tap==TAPS-1) begin
                    result_group<=group_index;tap<=0;
                    if(group_index==BINS/LANES-1) begin
                        busy<=0;done<=1;
                    end else group_index<=group_index+1'b1;
                end else tap<=tap+1'b1;
            end
        end
    end
endmodule
