module tb_fft_write_router;
    reg [3:0] valid;
    reg [7:0] banks;
    reg [27:0] rows;
    reg [191:0] data;
    wire [7:0] enables;
    wire [55:0] addresses;
    wire [383:0] values;
    wire conflict;
    pmw_fft_write_router dut(.*);
    integer m,i,b,p;
    integer counts[0:3];
    reg expected;
    initial begin
        valid=15;
        for(i=0;i<4;i=i+1) begin rows[i*7+:7]=i;data[i*48+:48]=100+i;end
        for(m=0;m<256;m=m+1) begin
            banks=m;expected=0;
            for(b=0;b<4;b=b+1) counts[b]=0;
            for(i=0;i<4;i=i+1) begin
                b=(m>>(2*i))&3;counts[b]=counts[b]+1;
                if(counts[b]>2) expected=1;
            end
            #1;
            if(conflict!=expected) $fatal(1,"conflict");
            if(expected) begin if(enables!=0) $fatal(1,"unsafe write");end
            else begin
                for(b=0;b<4;b=b+1) counts[b]=0;
                for(i=0;i<4;i=i+1) begin
                    b=(m>>(2*i))&3;p=2*b+counts[b];counts[b]=counts[b]+1;
                    if(!enables[p] || addresses[p*7+:7]!=i || values[p*48+:48]!=100+i)
                        $fatal(1,"routing");
                end
            end
        end
        valid=3;banks=0;rows=0;#1;
        if(!conflict || enables!=0) $fatal(1,"same row collision");
        $display("PASS FFT write router");$finish;
    end
endmodule
