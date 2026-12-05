// Reference phase scheduler, one coefficient per accepted cycle.
// External memory must supply sample at (frame_base + sample_offset) modulo ring size.
module pmw_phase_scheduler #(
    parameter integer BINS=512,
    parameter integer TAPS_PER_BIN=16,
    parameter integer PHASE_W=$clog2(BINS),
    parameter integer TAP_W=$clog2(TAPS_PER_BIN),
    parameter integer ADDR_W=$clog2(BINS*TAPS_PER_BIN)
)(
    input wire clk, rst, start, ready,
    output reg busy,
    output wire valid,
    output reg [PHASE_W-1:0] phase,
    output reg [TAP_W-1:0] tap,
    output wire [ADDR_W-1:0] sample_offset,
    output wire first, last,
    output reg done
);
    assign valid=busy;
    assign sample_offset=tap*BINS+phase;
    assign first=(tap==0);
    assign last=(tap==TAPS_PER_BIN-1);
    always @(posedge clk) begin
        if (rst) begin
            busy<=0; phase<=0; tap<=0; done<=0;
        end else begin
            done<=0;
            if (!busy && start) begin
                busy<=1; phase<=0; tap<=0;
            end else if (busy && ready) begin
                if (last) begin
                    tap<=0;
                    if (phase==BINS-1) begin
                        busy<=0; done<=1;
                    end else phase<=phase+1'b1;
                end else tap<=tap+1'b1;
            end
        end
    end
endmodule
