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
    // Decode each legal stage once. Address A inserts a zero at that
    // position in k; address B sets that bit without an adder. Twiddle
    // selects fixed shifts of the appropriate low bits of k.
    wire [W-1:0] stage_select;
    genvar stage_idx, lane_idx, bit_idx, source_stage;
    for(stage_idx=0;stage_idx<W;stage_idx=stage_idx+1) begin: decode_stage
        assign stage_select[stage_idx]=stage==stage_idx;
    end
    for(lane_idx=0;lane_idx<LANES;lane_idx=lane_idx+1) begin: lane
        wire [W-1:0] k;
        if((LANES&(LANES-1))==0) assign k=index|lane_idx;
        else assign k=index+lane_idx;
        for(bit_idx=0;bit_idx<W;bit_idx=bit_idx+1) begin: address_bit
            wire [W-1:0] twiddle_terms;
            for(source_stage=0;source_stage<W;source_stage=source_stage+1) begin: fixed_source
                localparam integer SOURCE_BIT=bit_idx-(W-1-source_stage);
                if(SOURCE_BIT>=0 && SOURCE_BIT<source_stage)
                    assign twiddle_terms[source_stage]=stage_select[source_stage]&k[SOURCE_BIT];
                else assign twiddle_terms[source_stage]=1'b0;
            end
            if(bit_idx==0)
                assign addr_a[lane_idx*W+bit_idx]=(stage!=0)&k[bit_idx];
            else if(bit_idx==W-1)
                assign addr_a[lane_idx*W+bit_idx]=(stage<bit_idx)&k[bit_idx-1];
            else
                assign addr_a[lane_idx*W+bit_idx]=((stage>bit_idx)&k[bit_idx])|
                                                   ((stage<bit_idx)&k[bit_idx-1]);
            assign addr_b[lane_idx*W+bit_idx]=addr_a[lane_idx*W+bit_idx]|stage_select[bit_idx];
            assign twiddle[lane_idx*W+bit_idx]=|twiddle_terms;
        end
    end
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
