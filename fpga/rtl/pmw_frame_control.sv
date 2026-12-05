// Frame admission controller. On overload stop admitting frames until reset;
// never silently reuse overwritten IQ. Absolute counters are modulo 2^64.
module pmw_frame_control #(
    parameter integer TAPS=4096,HOP=128,DEPTH=8192,
    parameter integer AW=$clog2(DEPTH)
)(
    input wire clk,rst,write_valid,worker_busy,
    output reg start,
    output reg [AW-1:0] frame_base,
    output reg [63:0] frame_index,
    output reg overflow
);
    reg [63:0] received,next_base;
    wire [63:0] available=received-next_base;
    always @(posedge clk) begin
        if(rst) begin
            received<=0;next_base<=0;start<=0;frame_base<=0;
            frame_index<=0;overflow<=0;
        end else begin
            start<=0;
            if(write_valid) received<=received+1'b1;
            if(!overflow) begin
                if((available>=DEPTH && write_valid) ||
                   ((worker_busy || start) && received-frame_index>=DEPTH && write_valid))
                    overflow<=1;
                else if(!worker_busy && !start && available>=TAPS) begin
                    start<=1;frame_base<=next_base[AW-1:0];
                    frame_index<=next_base;next_base<=next_base+HOP;
                end
            end
        end
    end
endmodule
