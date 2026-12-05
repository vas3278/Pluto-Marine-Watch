// Banked IQ ring, one sequential write and one parallel synchronous read.
// Caller guarantees aligned frame_base, no overwrite of live frame, and
// no simultaneous read/write of the same physical address.
module pmw_iq_ring #(
    parameter integer DEPTH=8192, LANES=4,
    parameter integer AW=$clog2(DEPTH),
    parameter integer BW=$clog2(LANES)
)(
    input wire clk,rst,write_valid,read_valid,
    input wire [31:0] write_iq,
    input wire [AW-1:0] read_base,
    output reg [AW-1:0] write_pointer,
    output reg result_valid,
    output wire [LANES*16-1:0] samples_i,samples_q
);
    always @(posedge clk) begin
        if(rst) begin write_pointer<=0;result_valid<=0;end
        else begin
            if(write_valid) write_pointer<=write_pointer+1'b1;
            result_valid<=read_valid;
        end
    end
    genvar b;
    generate for(b=0;b<LANES;b=b+1) begin: bank
        (* ram_style="block" *) reg [31:0] mem [0:DEPTH/LANES-1];
        reg [31:0] data;
        always @(posedge clk) begin
            if(!rst && write_valid && write_pointer[BW-1:0]==b)
                mem[write_pointer[AW-1:BW]]<=write_iq;
            if(!rst && read_valid)
                data<=mem[read_base[AW-1:BW]];
        end
        assign samples_i[b*16+:16]=data[15:0];
        assign samples_q[b*16+:16]=data[31:16];
    end endgenerate
endmodule
