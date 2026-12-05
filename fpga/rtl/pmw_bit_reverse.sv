// Bit-reversed input address for radix-2 DIT FFT.
module pmw_bit_reverse #(parameter integer W=9)(
    input wire [W-1:0] address,
    output wire [W-1:0] reversed
);
    genvar i;
    generate for(i=0;i<W;i=i+1) begin: bit_map
        assign reversed[i]=address[W-1-i];
    end endgenerate
endmodule
