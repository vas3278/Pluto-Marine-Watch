// One complex sample times a real coefficient; two signed MACs.
module pmw_fir_mac(
    input wire clk, rst, in_valid, first, last,
    input wire signed [15:0] sample_i, sample_q, coefficient,
    output reg out_valid,
    output reg signed [47:0] sum_i, sum_q
);
    reg signed [47:0] acc_i, acc_q;
    wire signed [31:0] prod_i = sample_i * coefficient;
    wire signed [31:0] prod_q = sample_q * coefficient;
    wire signed [47:0] term_i = prod_i;
    wire signed [47:0] term_q = prod_q;
    wire signed [47:0] next_i = (first ? 48'sd0 : acc_i) + term_i;
    wire signed [47:0] next_q = (first ? 48'sd0 : acc_q) + term_q;
    always @(posedge clk) begin
        if (rst) begin
            acc_i <= 0; acc_q <= 0;
            sum_i <= 0; sum_q <= 0;
            out_valid <= 0;
        end else begin
            out_valid <= in_valid && last;
            if (in_valid) begin
                acc_i <= next_i; acc_q <= next_q;
                if (last) begin sum_i <= next_i; sum_q <= next_q; end
            end
        end
    end
endmodule

// Standard dynamic phase path: the consumer captures a completed sum only
// when out_valid is high. A single accumulator can therefore expose its
// registered result directly, eliminating a second wide result bank.
// Signed 16x16 products summed over TAPS require 32+ceil(log2(TAPS)) bits.
// Keep the public valid-cycle 48-bit result bit-exact and leave static
// profiles on pmw_fir_mac, whose invalid-cycle sum is held indefinitely.
module pmw_fir_mac_stream #(parameter integer TAPS=16,
    parameter integer ACC_W=32+$clog2(TAPS))(
    input wire clk, rst, in_valid, first, last,
    input wire signed [15:0] sample_i, sample_q, coefficient,
    output reg out_valid,
    output wire signed [47:0] sum_i, sum_q
);
    (* use_dsp = "yes" *) reg signed [ACC_W-1:0] acc_i, acc_q;
    wire signed [31:0] prod_i = sample_i * coefficient;
    wire signed [31:0] prod_q = sample_q * coefficient;
    assign sum_i = acc_i;
    assign sum_q = acc_q;
    always @(posedge clk) begin
        if (rst) begin
            acc_i <= 0; acc_q <= 0;
            out_valid <= 0;
        end else begin
            out_valid <= in_valid && last;
            if (in_valid) begin
                if (first) begin acc_i <= prod_i; acc_q <= prod_q; end
                else begin acc_i <= acc_i + prod_i; acc_q <= acc_q + prod_q; end
            end
        end
    end
endmodule
