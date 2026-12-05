// Route four writes to four dual-port banks. Flag a third write or same-row collision.
module pmw_fft_write_router #(parameter integer AW=7,DW=48)(
    input wire [3:0] valid,
    input wire [7:0] banks,
    input wire [4*AW-1:0] rows,
    input wire [4*DW-1:0] data,
    output reg [7:0] enables,
    output reg [8*AW-1:0] addresses,
    output reg [8*DW-1:0] values,
    output reg conflict
);
    integer i,b,p;
    always @* begin
        enables=0;addresses=0;values=0;conflict=0;b=0;p=0;
        for(i=0;i<4;i=i+1) if(valid[i]) begin
            b=banks[i*2+:2];p=2*b;
            if(enables[p]) begin
                if(addresses[p*AW+:AW]==rows[i*AW+:AW]) conflict=1;
                p=p+1;
            end
            if(enables[p]) conflict=1;
            else begin
                enables[p]=1;
                addresses[p*AW+:AW]=rows[i*AW+:AW];
                values[p*DW+:DW]=data[i*DW+:DW];
            end
        end
        if(conflict) enables=0;
    end
endmodule
