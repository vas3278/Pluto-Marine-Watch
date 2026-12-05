module tb_phase_scheduler;
    reg clk=0; always #5 clk=~clk;
    reg rst=1,start=0,ready=0;
    wire busy,valid,first,last,done;
    wire [7:0] phase;
    wire [3:0] tap;
    wire [11:0] sample_offset;
    pmw_phase_scheduler #(.BINS(256)) dut(.*);
    integer count=0, cycles=0;
    initial begin
        repeat(2) @(negedge clk);
        rst=0; start=1;
        @(negedge clk); start=0;
        while (busy) begin
            ready=(cycles%7!=0);
            #1;
            if (!valid || phase!=count/16 || tap!=count%16 ||
                sample_offset!=(count%16)*256+count/16 ||
                first!=(count%16==0) || last!=(count%16==15))
                $fatal(1,"scheduler mismatch %0d",count);
            @(posedge clk);
            if (ready) count=count+1;
            cycles=cycles+1;
            @(negedge clk);
            if (cycles>6000) $fatal(1,"timeout");
        end
        if (!done || count!=4096) $fatal(1,"incomplete frame");
        $display("PASS scheduler %0d taps",count);
        $finish;
    end
endmodule
