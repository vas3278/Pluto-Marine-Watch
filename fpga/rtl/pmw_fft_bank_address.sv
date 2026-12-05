// Stage-dependent FFT bank address. Four banks, bijective mapping.
module pmw_fft_bank_address #(parameter integer W=9, SW=$clog2(W+1))(
    input wire [W-1:0] address,
    input wire [SW-1:0] stage,
    output reg [1:0] bank,
    output reg [W-3:0] row
);
    integer b,j,lane_bit;
    always @* begin
        lane_bit=(stage==0)?1:0;
        bank={address[lane_bit],address[stage]};
        row=0;j=0;
        for(b=0;b<W;b=b+1)
            if(b!=stage && b!=lane_bit) begin
                row[j]=address[b];j=j+1;
            end
    end
endmodule
