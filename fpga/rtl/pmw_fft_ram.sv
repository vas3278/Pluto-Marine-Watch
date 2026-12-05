// Two symmetric synchronous ports. Simultaneous writes to one row forbidden.
module pmw_fft_ram #(
    parameter integer AW=7, DW=48
)(
    input wire clk,
    input wire en_a,we_a,en_b,we_b,
    input wire [AW-1:0] addr_a,addr_b,
    input wire [DW-1:0] din_a,din_b,
    output reg [DW-1:0] dout_a,dout_b
);
    (* ram_style="block" *) reg [DW-1:0] mem [0:(1<<AW)-1];
    always @(posedge clk) if(en_a) begin
        if(we_a) mem[addr_a]<=din_a;
        else dout_a<=mem[addr_a];
    end
    always @(posedge clk) if(en_b) begin
        if(we_b) mem[addr_b]<=din_b;
        else dout_b<=mem[addr_b];
    end
endmodule
