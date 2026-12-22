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
// Area01 mapped each complex lane to two DSPs plus about 320 LUTs.
// Specify the hard multiplier, feedback adder and result register together.
module pmw_fir_mac_stream #(parameter integer TAPS=16,
    parameter integer ACC_W=32+$clog2(TAPS),
    parameter integer USE_XILINX_DSP=
`ifdef SYNTHESIS
        1
`else
        0
`endif
)(
    input wire clk, rst, in_valid, first, last,
    input wire signed [15:0] sample_i, sample_q, coefficient,
    output reg out_valid,
    output wire signed [47:0] sum_i, sum_q
);
    always @(posedge clk) begin
        if (rst) out_valid <= 0;
        else out_valid <= in_valid && last;
    end
    generate if (USE_XILINX_DSP) begin: hard_mac
        wire signed [47:0] dsp_sum_i, dsp_sum_q;
        wire [6:0] mac_mode = first ? 7'b0000101 : 7'b0100101;
        assign sum_i = $signed(dsp_sum_i[ACC_W-1:0]);
        assign sum_q = $signed(dsp_sum_q[ACC_W-1:0]);
        for (genvar component=0; component<2; component=component+1) begin: component_lane
            wire signed [15:0] sample_value = component == 0 ? sample_i : sample_q;
            wire [47:0] component_sum;
            if (component == 0) assign dsp_sum_i = component_sum;
            else assign dsp_sum_q = component_sum;
            // P receives M (first) or M + P (later). Only P is registered,
            // so accepted inputs, sum and valid retain their original cycles.
            // Upper unused accumulator bits cannot affect the low ACC_W bits.
            DSP48E1 #(
                .AREG(0),.ACASCREG(0),.BREG(0),.BCASCREG(0),
                .CREG(0),.DREG(0),.ADREG(0),.MREG(0),.PREG(1),
                .INMODEREG(0),.OPMODEREG(0),.ALUMODEREG(0),
                .CARRYINREG(0),.CARRYINSELREG(0),
                .USE_DPORT("FALSE"),.USE_MULT("MULTIPLY"),.USE_SIMD("ONE48")
            ) dsp_mac_inst (
                .A({{14{sample_value[15]}},sample_value}),
                .B({{2{coefficient[15]}},coefficient}),
                .ACIN(30'd0),.BCIN(18'd0),.PCIN(48'd0),.C(48'd0),.D(25'd0),
                .INMODE(5'd0),.OPMODE(mac_mode),.ALUMODE(4'd0),
                .CARRYIN(1'b0),.CARRYCASCIN(1'b0),.CARRYINSEL(3'd0),.MULTSIGNIN(1'b0),
                .CEA1(1'b0),.CEA2(1'b0),.CEB1(1'b0),.CEB2(1'b0),.CEC(1'b0),.CED(1'b0),
                .CEAD(1'b0),.CEM(1'b0),.CECTRL(1'b0),.CEINMODE(1'b0),.CEALUMODE(1'b0),
                .CECARRYIN(1'b0),.CEP(in_valid),
                .RSTA(1'b0),.RSTB(1'b0),.RSTC(1'b0),.RSTD(1'b0),.RSTM(1'b0),
                .RSTCTRL(1'b0),.RSTINMODE(1'b0),.RSTALUMODE(1'b0),.RSTALLCARRYIN(1'b0),
                .RSTP(rst),.CLK(clk),.P(component_sum)
            );
        end
    end else begin: behavioral_mac
        reg signed [ACC_W-1:0] acc_i, acc_q;
        wire signed [31:0] prod_i = sample_i * coefficient;
        wire signed [31:0] prod_q = sample_q * coefficient;
        assign sum_i = acc_i;
        assign sum_q = acc_q;
        always @(posedge clk) begin
            if (rst) begin
                acc_i <= 0; acc_q <= 0;
            end else if (in_valid) begin
                if (first) begin acc_i <= prod_i; acc_q <= prod_q; end
                else begin acc_i <= acc_i + prod_i; acc_q <= acc_q + prod_q; end
            end
        end
    end endgenerate
endmodule
