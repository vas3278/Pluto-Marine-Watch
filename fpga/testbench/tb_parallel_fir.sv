module tb_parallel_fir;
    reg clk=0; always #5 clk=~clk;
    reg rst=1,start=0,ready=0;
    wire busy,done,request,result_valid;
    wire [5:0] result_group;
    wire [47:0] offsets;
    wire [191:0] sums_i,sums_q;
    wire [63:0] samples_i,samples_q,coefficients;
    genvar l;
    generate for(l=0;l<4;l=l+1) begin
        assign samples_i[l*16+:16]={4'b0,offsets[l*12+:12]};
        assign samples_q[l*16+:16]=16'hffff;
        assign coefficients[l*16+:16]=16'd2;
    end endgenerate
    pmw_parallel_fir dut(.*);
    integer cycles=0,groups=0,k,expected;
    initial begin
        repeat(2) @(negedge clk);
        rst=0;start=1;
        @(negedge clk);start=0;
        while(busy) begin
            ready=(cycles%7!=0);
            @(posedge clk); #1;
            if(result_valid) begin
                if(result_group!=groups) $fatal(1,"group order");
                for(k=0;k<4;k=k+1) begin
                    expected=2*(16*(groups*4+k)+256*120);
                    if($signed(sums_i[k*48+:48])!=expected ||
                       $signed(sums_q[k*48+:48])!=-32) $fatal(1,"sum mismatch");
                end
                groups=groups+1;
            end
            cycles=cycles+1;
            @(negedge clk);
            if(cycles>1500) $fatal(1,"timeout");
        end
        if(!done || groups!=64) $fatal(1,"incomplete");
        $display("PASS parallel FIR %0d groups in %0d cycles",groups,cycles);
        $finish;
    end
endmodule
