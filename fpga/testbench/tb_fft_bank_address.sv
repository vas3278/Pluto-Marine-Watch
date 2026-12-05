module tb_fft_bank_address;
    reg [8:0] address;
    reg [3:0] stage;
    wire [1:0] bank;
    wire [6:0] row;
    pmw_fft_bank_address dut(.*);
    reg [511:0] seen;
    integer s,a,b,j,lane_bit,e;
    initial begin
        for(s=0;s<9;s=s+1) begin
            stage=s;seen=0;lane_bit=(s==0)?1:0;
            for(a=0;a<512;a=a+1) begin
                address=a;e=0;j=0;
                for(b=0;b<9;b=b+1)
                    if(b!=s && b!=lane_bit) begin
                        e=e|(((a>>b)&1)<<j);j=j+1;
                    end
                #1;
                if(bank!=(((a>>s)&1)|(((a>>lane_bit)&1)<<1)) || row!=e)
                    $fatal(1,"mapping");
                if(seen[{bank,row}]) $fatal(1,"collision");
                seen[{bank,row}]=1;
            end
            if(!(&seen)) $fatal(1,"missing address");
        end
        $display("PASS FFT bank address");$finish;
    end
endmodule
