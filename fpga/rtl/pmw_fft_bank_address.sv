// Stage-dependent FFT bank address. Four banks, bijective mapping.
module pmw_fft_bank_address #(parameter integer W=9, SW=$clog2(W+1))(
    input wire [W-1:0] address,
    input wire [SW-1:0] stage,
    output wire [1:0] bank,
    output wire [W-3:0] row
);
    // Stage zero removes bits 0 and 1. All other stages remove bit 0
    // and the selected stage bit. Each row bit needs only two sources.
    assign bank={stage==0 ? address[1] : address[0],address[stage]};
    genvar row_bit;
    for(row_bit=0;row_bit<W-2;row_bit=row_bit+1) begin: row_mux
        assign row[row_bit]=(stage<=row_bit+1)?address[row_bit+2]:address[row_bit+1];
    end
endmodule
