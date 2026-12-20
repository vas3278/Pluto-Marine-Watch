// Symmetric rounding, matching fixed_pfb.round_shift; saturate to FFT width.
module pmw_phase_scale #(
    parameter integer SHIFT=8, WIDTH=24
)(
    input wire signed [47:0] value,
    output wire signed [WIDTH-1:0] scaled,
    output wire saturated
);
    wire signed [48:0] extended=value;
    wire signed [48:0] rounded;
    generate if(SHIFT==0) begin
        assign rounded=extended;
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
