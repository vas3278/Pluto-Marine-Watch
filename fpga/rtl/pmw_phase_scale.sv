// Symmetric rounding, matching fixed_pfb.round_shift; saturate to FFT width.
module pmw_phase_scale #(
    parameter integer SHIFT=8, WIDTH=24, REDUCED_CARRY=0
)(
    input wire signed [47:0] value,
    output wire signed [WIDTH-1:0] scaled,
    output wire saturated
);
    wire signed [48:0] extended=value;
    wire signed [48:0] rounded;
    generate if(SHIFT==0) begin
        assign rounded=extended;
    end else if(REDUCED_CARRY && SHIFT<48) begin
        localparam integer HIGH_WIDTH=49-SHIFT;
        // The discarded bits decide whether the floor increments. An exact
        // tie uses the floor for negative values, rounding away from zero.
        wire carry_up=extended[SHIFT-1]&&(!extended[48]||
             (extended[SHIFT-1:0]!=({{(SHIFT-1){1'b0}},1'b1}<<(SHIFT-1))));
        wire signed [HIGH_WIDTH-1:0] high_part=$signed(extended[48:SHIFT]);
        wire signed [HIGH_WIDTH-1:0] incremented=high_part+$signed({{(HIGH_WIDTH-1){1'b0}},carry_up});
        assign rounded=incremented;
    end else if(SHIFT<48) begin
        // For a signed arithmetic shift, ties away from zero need half
        // for nonnegative inputs, and half minus one for negative inputs.
        // The 49-bit sum cannot overflow with a signed 48-bit input here.
        localparam signed [48:0] HALF=49'sd1 << (SHIFT-1);
        wire signed [48:0] bias=extended[48]?HALF-49'sd1:HALF;
        assign rounded=(extended+bias)>>>SHIFT;
    end else begin
        wire signed [48:0] magnitude=extended<0 ? -extended : extended;
        wire signed [48:0] m=(magnitude+(49'sd1<<(SHIFT-1)))>>>SHIFT;
        assign rounded=extended<0 ? -m : m;
    end endgenerate
    localparam signed [48:0] HI=(49'sd1<<(WIDTH-1))-1;
    localparam signed [48:0] LO=-(49'sd1<<(WIDTH-1));
    assign saturated=rounded>HI || rounded<LO;
    assign scaled=rounded>HI ? HI[WIDTH-1:0] :
                  rounded<LO ? LO[WIDTH-1:0] : rounded[WIDTH-1:0];
endmodule
