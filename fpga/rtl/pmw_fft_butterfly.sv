// Fixed 24-bit radix-2 FFT butterfly, Q2.16 twiddles, scale by 1/2.
module pmw_fft_butterfly #(parameter integer TIMING_PIPE=0)(
    input wire clk, rst, in_valid,
    input wire signed [23:0] ar, ai, br, bi,
    input wire signed [17:0] wr, wi,
    output reg out_valid,
    output reg signed [23:0] y0r, y0i, y1r, y1i,
    output reg [2:0] saturation_count
);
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

 generate if(TIMING_PIPE) begin: timing_pipeline

 // Timing variant: product → complex sum → Q16 rounding → butterfly sum
 // → divide/round → saturate. All operations match the original for full
 // signed inputs. Two 42-bit products fit in 43 bits; after dividing by
 // 2^16 the result uses 27 signed bits, and adding A uses 28 signed bits.
 reg [4:0] pipe_valid;
 reg signed [23:0] ar_p[0:2],ai_p[0:2];
 reg signed [41:0] rr_p,ii_p,ri_p,ir_p;
 reg signed [42:0] re_sum,im_sum;
 reg signed [26:0] re_tw,im_tw,h0r,h0i,h1r,h1i;
 reg signed [27:0] u0r,u0i,u1r,u1i;
 wire signed [27:0] ax={{4{ar_p[2][23]}},ar_p[2]},ay={{4{ai_p[2][23]}},ai_p[2]};
 wire signed [27:0] tx={re_tw[26],re_tw},ty={im_tw[26],im_tw};
 function automatic signed [26:0] q16(input signed [42:0] x);
 begin
 // Arithmetic floor + carry. At an exact negative tie keep the floor.
 q16=$signed(x[42:16])+(x[15]&&(!x[42]||(|x[14:0]))?27'sd1:27'sd0);
 end
 endfunction
 function automatic signed [26:0] half_away(input signed [27:0] x);
 begin half_away=$signed(x[27:1])+(!x[27]&&x[0]?27'sd1:27'sd0);end
 endfunction
 always @(posedge clk) begin
 if(rst) begin
 pipe_valid<=0;out_valid<=0;y0r<=0;y0i<=0;y1r<=0;y1i<=0;saturation_count<=0;
 end else begin
 pipe_valid<={pipe_valid[3:0],in_valid};out_valid<=pipe_valid[4];
 if(in_valid) begin
 ar_p[0]<=ar;ai_p[0]<=ai;
 rr_p<=br*wr;ii_p<=bi*wi;ri_p<=br*wi;ir_p<=bi*wr;
 end
 if(pipe_valid[0]) begin
 ar_p[1]<=ar_p[0];ai_p[1]<=ai_p[0];
 re_sum<=$signed({rr_p[41],rr_p})-$signed({ii_p[41],ii_p});
 im_sum<=$signed({ri_p[41],ri_p})+$signed({ir_p[41],ir_p});
 end
 if(pipe_valid[1]) begin
 ar_p[2]<=ar_p[1];ai_p[2]<=ai_p[1];
 re_tw<=q16(re_sum);im_tw<=q16(im_sum);
 end
 if(pipe_valid[2]) begin
 u0r<=ax+tx;u0i<=ay+ty;u1r<=ax-tx;u1i<=ay-ty;
 end
 if(pipe_valid[3]) begin
 h0r<=half_away(u0r);h0i<=half_away(u0i);h1r<=half_away(u1r);h1i<=half_away(u1i);
 end
 if(pipe_valid[4]) begin
 y0r<=sat(h0r);y0i<=sat(h0i);y1r<=sat(h1r);y1i<=sat(h1i);
 saturation_count<={2'b0,overflow(h0r)}+{2'b0,overflow(h0i)}
                  +{2'b0,overflow(h1r)}+{2'b0,overflow(h1i)};
 end
 end
 end
 end else begin: original_pipeline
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
 end endgenerate
endmodule
