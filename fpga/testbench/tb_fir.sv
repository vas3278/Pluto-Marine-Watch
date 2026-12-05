module tb_fir;
    reg clk=0; always #5 clk=~clk;
    reg rst=1,in_valid=0,first=0,last=0;
    reg signed [15:0] sample_i,sample_q,coefficient;
    wire out_valid;
    wire signed [47:0] sum_i,sum_q;
    pmw_fir_mac dut(.*);
    integer fd,rc,v,f,l,a,b,c,count=0;
    reg signed [63:0] ei,eq;
    initial begin
        fd=$fopen("fir_vectors.txt","r");
        if (!fd) $fatal(1,"cannot read FIR vectors");
        repeat(2) @(negedge clk);
        rst=0;
        rc=$fscanf(fd,"%d %d %d %d %d %d %d %d",v,f,l,a,b,c,ei,eq);
        while (rc==8) begin
            in_valid=v; first=f; last=l; sample_i=a; sample_q=b; coefficient=c;
            @(posedge clk); #1;
            if (out_valid !== ((v!=0)&&(l!=0))) $fatal(1,"FIR valid mismatch");
            if (v!=0 && l!=0) begin
                if ($signed(sum_i)!=ei || $signed(sum_q)!=eq) $fatal(1,"FIR sum mismatch");
                count=count+1;
            end
            @(negedge clk);
            rc=$fscanf(fd,"%d %d %d %d %d %d %d %d",v,f,l,a,b,c,ei,eq);
        end
        if (rc!=-1 && !(rc==0 && $feof(fd))) $fatal(1,"invalid FIR vector");
        if (count<10) $fatal(1,"too few FIR vectors");
        $display("PASS FIR %0d accumulated phases",count);
        $finish;
    end
endmodule
