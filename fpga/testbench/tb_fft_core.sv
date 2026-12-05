module tb_fft_core;
    reg clk=0;always #5 clk=~clk;
    reg rst=1,load=0,start=0;
    reg [7:0] load_address,read_address;
    reg signed [23:0] load_i,load_q;
    wire signed [23:0] read_i,read_q;
    wire busy,done;
    pmw_fft_core dut(.*);
    integer fd,k,rc,ri,rq,ei,eq,cycles;
    initial begin
        fd=$fopen("fft_frame.txt","r");
        if(!fd) $fatal(1,"missing vectors");
        repeat(2) @(negedge clk);rst=0;
        for(k=0;k<256;k=k+1) begin
            rc=$fscanf(fd,"%d %d",ri,rq);
            if(rc!=2) $fatal(1,"input vector");
            load=1;load_address=k;load_i=ri;load_q=rq;
            @(negedge clk);
        end
        load=0;start=1;@(negedge clk);start=0;cycles=0;
        while(!done) begin
            @(negedge clk);cycles=cycles+1;
            if(cycles>4000) $fatal(1,"FFT timeout");
        end
        for(k=0;k<256;k=k+1) begin
            rc=$fscanf(fd,"%d %d",ei,eq);
            read_address=k;#1;
            if(rc!=2 || read_i!==ei || read_q!==eq)
                $fatal(1,"FFT mismatch bin %0d got %d %d expected %d %d",k,read_i,read_q,ei,eq);
        end
        $fclose(fd);$display("PASS full FFT in %0d cycles",cycles);$finish;
    end
endmodule
