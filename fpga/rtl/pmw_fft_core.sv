// Functional FFT reference core. Sequential butterflies; not real-time architecture.
module pmw_fft_core #(
    parameter integer N=256,W=$clog2(N),
    parameter TWIDDLE_FILE="twiddle.mem"
)(
    input wire clk,rst,load,start,
    input wire [W-1:0] load_address,read_address,
    input wire signed [23:0] load_i,load_q,
    output wire signed [23:0] read_i,read_q,
    output reg busy,done
);
    reg signed [23:0] mi[0:N-1],mq[0:N-1];
    reg [35:0] rom[0:N/2-1];
    initial $readmemh(TWIDDLE_FILE,rom);
    reg [W-1:0] k;
    integer stage;
    reg pending;
    wire [W-1:0] h=1<<stage;
    wire [W-1:0] j=k&(h-1);
    wire [W-1:0] a=((k>>stage)<<(stage+1))|j;
    wire [W-1:0] b=a+h;
    wire [W-1:0] tw=j<<(W-1-stage);
    wire [W-1:0] rev;
    genvar z;
    generate for(z=0;z<W;z=z+1) begin: reverse
        assign rev[z]=load_address[W-1-z];
    end endgenerate
    wire valid;
    wire signed [23:0] y0r,y0i,y1r,y1i;
    wire [2:0] saturation_count;
    pmw_fft_butterfly butterfly(.clk(clk),.rst(rst),.in_valid(busy&&!pending),
        .ar(mi[a]),.ai(mq[a]),.br(mi[b]),.bi(mq[b]),
        .wr(rom[tw][35:18]),.wi(rom[tw][17:0]),
        .out_valid(valid),.y0r(y0r),.y0i(y0i),.y1r(y1r),.y1i(y1i),
        .saturation_count(saturation_count));
    assign read_i=mi[read_address];assign read_q=mq[read_address];
    always @(posedge clk) begin
        if(rst) begin busy<=0;done<=0;k<=0;stage<=0;pending<=0;end
        else begin
            done<=0;
            if(!busy) begin
                if(load) begin mi[rev]<=load_i;mq[rev]<=load_q;end
                if(start) begin busy<=1;k<=0;stage<=0;pending<=0;end
            end else if(!pending) pending<=1;
            else if(valid) begin
                mi[a]<=y0r;mq[a]<=y0i;mi[b]<=y1r;mq[b]<=y1i;
                pending<=0;
                if(k==N/2-1) begin
                    k<=0;
                    if(stage==W-1) begin busy<=0;done<=1;end
                    else stage<=stage+1;
                end else k<=k+1'b1;
            end
        end
    end
endmodule
