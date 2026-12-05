// Radix-2 DIT address scheduler. Drain outstanding butterflies at each stage.
module pmw_fft_schedule #(
    parameter integer N=256, LANES=1,
    parameter integer W=$clog2(N), SW=$clog2(W+1)
)(
    input wire clk,rst,start,ready,drained,
    output reg busy,done,
    output wire valid,
    output reg [SW-1:0] stage,
    output wire [LANES*W-1:0] addr_a,addr_b,twiddle
);
    reg [W-1:0] index;
    reg waiting;
    assign valid=busy && !waiting;
    genvar l;
    generate for(l=0;l<LANES;l=l+1) begin: lane
        wire [W-1:0] k=index+l;
        wire [W-1:0] halfspan=1<<stage;
        wire [W-1:0] j=k & (halfspan-1);
        wire [W-1:0] a=((k>>stage)<<(stage+1)) | j;
        assign addr_a[l*W+:W]=a;
        assign addr_b[l*W+:W]=a+halfspan;
        assign twiddle[l*W+:W]=j<<(W-1-stage);
    end endgenerate
    always @(posedge clk) begin
        if(rst) begin busy<=0;done<=0;stage<=0;index<=0;waiting<=0;end
        else begin
            done<=0;
            if(!busy && start) begin busy<=1;stage<=0;index<=0;waiting<=0;end
            else if(valid && ready) begin
                if(index==N/2-LANES) waiting<=1;
                else index<=index+LANES;
            end else if(busy && waiting && drained) begin
                waiting<=0;index<=0;
                if(stage==W-1) begin busy<=0;done<=1;end
                else stage<=stage+1'b1;
            end
        end
    end
endmodule
