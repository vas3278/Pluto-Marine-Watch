// Fixed 24-bit radix-2 FFT butterfly, Q2.16 twiddles, scale by 1/2.
module pmw_fft_butterfly(
    input wire clk, rst, in_valid,
    input wire signed [23:0] ar, ai, br, bi,
    input wire signed [17:0] wr, wi,
    output reg out_valid,
    output reg signed [23:0] y0r, y0i, y1r, y1i,
    output reg [2:0] saturation_count
);
    reg v;
    reg signed [23:0] ar1, ai1;
    reg signed [41:0] p0, p1, p2, p3;
    wire signed [47:0] p0w = p0;
    wire signed [47:0] p1w = p1;
    wire signed [47:0] p2w = p2;
    wire signed [47:0] p3w = p3;
    wire signed [47:0] awr = ar1;
    wire signed [47:0] awi = ai1;

    function automatic signed [47:0] round_shift;
        input signed [47:0] x;
        input integer n;
        reg signed [47:0] half;
        begin
            half = 48'sd1 <<< (n-1);
            if (x >= 0) round_shift = (x + half) >>> n;
            else round_shift = -(((-x) + half) >>> n);
        end
    endfunction
    function automatic signed [23:0] sat;
        input signed [47:0] x;
        begin
            if (x > 48'sd8388607) sat = 24'sh7fffff;
            else if (x < -48'sd8388608) sat = 24'sh800000;
            else sat = x[23:0];
        end
    endfunction
    function automatic overflow;
        input signed [47:0] x;
        begin overflow = (x > 48'sd8388607 || x < -48'sd8388608); end
    endfunction

    wire signed [47:0] tr = round_shift(p0w-p1w,16);
    wire signed [47:0] ti = round_shift(p2w+p3w,16);
    wire signed [47:0] a0r = round_shift(awr+tr,1);
    wire signed [47:0] a0i = round_shift(awi+ti,1);
    wire signed [47:0] a1r = round_shift(awr-tr,1);
    wire signed [47:0] a1i = round_shift(awi-ti,1);

    always @(posedge clk) begin
        if (rst) begin
            v <= 0; out_valid <= 0;
            ar1 <= 0; ai1 <= 0;
            p0 <= 0; p1 <= 0; p2 <= 0; p3 <= 0;
            y0r <= 0; y0i <= 0; y1r <= 0; y1i <= 0;
            saturation_count <= 0;
        end else begin
            v <= in_valid;
            out_valid <= v;
            if (in_valid) begin
                ar1 <= ar; ai1 <= ai;
                p0 <= br*wr; p1 <= bi*wi;
                p2 <= br*wi; p3 <= bi*wr;
            end
            if (v) begin
                y0r <= sat(a0r); y0i <= sat(a0i);
                y1r <= sat(a1r); y1i <= sat(a1i);
                saturation_count <= {2'b0,overflow(a0r)}+{2'b0,overflow(a0i)}
                                  + {2'b0,overflow(a1r)}+{2'b0,overflow(a1i)};
            end
        end
    end
endmodule
