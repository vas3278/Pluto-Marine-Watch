module tb_fft_schedule;
    reg clk=0;always #5 clk=~clk;
    reg rst=1,start=0,ready=0,drained=0;
    wire busy,done,valid;
    wire [3:0] stage;
    wire [17:0] addr_a,addr_b,twiddle;
    pmw_fft_schedule #(.N(512),.LANES(2)) dut(.*);
    integer count=0,s=0,k,j,a,l,cycles=0;
    initial begin
        repeat(2) @(negedge clk);rst=0;start=1;
        @(negedge clk);start=0;
        while(busy) begin
            ready=(cycles%5!=0);drained=(cycles%3==0);
            #1;
            if(valid && ready) begin
                if(stage!=s) $fatal(1,"stage");
                for(l=0;l<2;l=l+1) begin
                    k=count+l;j=k%(1<<s);a=(k>>s)*(2<<s)+j;
                    if(addr_a[l*9+:9]!=a || addr_b[l*9+:9]!=a+(1<<s) ||
                       twiddle[l*9+:9]!=j*(512>>(s+1))) $fatal(1,"address");
                end
                count=count+2;
                if(count==256) begin count=0;s=s+1;end
            end
            @(negedge clk);cycles=cycles+1;
            if(cycles>2000) $fatal(1,"timeout");
        end
        if(!done || s!=9) $fatal(1,"incomplete");
        $display("PASS FFT scheduler");$finish;
    end
endmodule
