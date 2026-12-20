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
        wire wr_en=!rst&&write_valid&&write_pointer[BW-1:0]==b;
        wire rd_en=!rst&&read_valid;
        // Vivado mapped the inference form to LUTRAM in Standard 04.
        // Explicit XPM selects a synchronous block RAM, with no content reset.
`ifdef SYNTHESIS
        wire [31:0] data;
        xpm_memory_sdpram #(
            .ADDR_WIDTH_A(AW-BW), .ADDR_WIDTH_B(AW-BW),
            .BYTE_WRITE_WIDTH_A(32), .CLOCKING_MODE("common_clock"),
            .ECC_MODE("no_ecc"), .MEMORY_INIT_FILE("none"), .MEMORY_INIT_PARAM("0"),
            .MEMORY_PRIMITIVE("block"), .MEMORY_SIZE(32*(DEPTH/LANES)),
            .READ_DATA_WIDTH_B(32), .READ_LATENCY_B(1), .READ_RESET_VALUE_B("0"),
            .RST_MODE_B("SYNC"), .USE_MEM_INIT(0), .WAKEUP_TIME("disable_sleep"),
            .WRITE_DATA_WIDTH_A(32), .WRITE_MODE_B("no_change")
        ) storage(
            .clka(clk), .clkb(clk), .ena(wr_en), .enb(rd_en), .wea(wr_en),
            .addra(write_pointer[AW-1:BW]), .addrb(read_base[AW-1:BW]),
            .dina(write_iq), .doutb(data), .regceb(1'b1), .rstb(1'b0),
            .sleep(1'b0), .injectdbiterra(1'b0), .injectsbiterra(1'b0),
            .dbiterrb(), .sbiterrb());
`else
        (* ram_style="block" *) reg [31:0] mem [0:DEPTH/LANES-1];
        reg [31:0] data;
        always @(posedge clk) begin
            if(wr_en)
                mem[write_pointer[AW-1:BW]]<=write_iq;
            if(rd_en)
                data<=mem[read_base[AW-1:BW]];
        end
`endif
        assign samples_i[b*16+:16]=data[15:0];
        assign samples_q[b*16+:16]=data[31:16];
    end endgenerate
endmodule
