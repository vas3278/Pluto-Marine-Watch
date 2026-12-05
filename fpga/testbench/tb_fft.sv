module tb_fft;
    reg clk=0; always #5 clk=~clk;
    reg rst=1, in_valid=0;
    reg signed [23:0] ar,ai,br,bi;
    reg signed [17:0] wr,wi;
    wire out_valid;
    wire signed [23:0] y0r,y0i,y1r,y1i;
    wire [2:0] saturation_count;
    pmw_fft_butterfly dut(.*);
    integer fd,rc,valid,aa,ab,ba,bb,cc,ss,e0,e1,e2,e3,es;
    integer p0=0,p1=0,p2=0,p3=0,ps=0,previous=0,count=0;
    task check_previous;
        begin
            if (out_valid !== (previous != 0)) $fatal(1,"FFT valid mismatch");
            if (previous != 0) begin
                if ($signed(y0r)!=p0 || $signed(y0i)!=p1 ||
                    $signed(y1r)!=p2 || $signed(y1i)!=p3 ||
                    saturation_count!=ps) $fatal(1,"FFT arithmetic mismatch at %0d",count);
                count=count+1;
            end
        end
    endtask
    initial begin
        fd=$fopen("fft_vectors.txt","r");
        if (!fd) $fatal(1,"cannot read FFT vectors");
        repeat(2) @(negedge clk);
        rst=0;
        rc=$fscanf(fd,"%d %d %d %d %d %d %d %d %d %d %d %d",
                   valid,aa,ab,ba,bb,cc,ss,e0,e1,e2,e3,es);
        while (rc==12) begin
            in_valid=valid;ar=aa;ai=ab;br=ba;bi=bb;wr=cc;wi=ss;
            @(posedge clk); #1; check_previous;
            previous=valid;p0=e0;p1=e1;p2=e2;p3=e3;ps=es;
            @(negedge clk);
            rc=$fscanf(fd,"%d %d %d %d %d %d %d %d %d %d %d %d",
                       valid,aa,ab,ba,bb,cc,ss,e0,e1,e2,e3,es);
        end
        if (rc!=-1 && !(rc==0 && $feof(fd))) $fatal(1,"invalid FFT vector");
        in_valid=0;
        @(posedge clk); #1; check_previous;
        @(negedge clk); previous=0;
        @(posedge clk); #1; check_previous;
        if (count<100) $fatal(1,"too few FFT vectors");
        $display("PASS FFT %0d valid vectors",count);
        $finish;
    end
endmodule
