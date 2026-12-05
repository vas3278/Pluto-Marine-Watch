module tb_fir_frontend;
    reg clk=0;always #5 clk=~clk;
    reg rst=1,write_valid=0;
    reg [31:0] write_iq;
    wire overflow,result_valid,frame_done;
    wire [1:0] result_group;
    wire [191:0] sums_i,sums_q;
    wire [63:0] frame_index;
    pmw_fir_frontend #(.BINS(16),.LANES(4),.TAPS(4),.COEFF_FILE("frontend.mem")) dut(.*);
    integer n,g=0,l,expected,cycles=0;
    initial begin
        repeat(2) @(negedge clk);rst=0;
        for(n=0;n<64;n=n+1) begin
            write_valid=1;write_iq={16'hffff,n[15:0]};
            @(negedge clk);
        end
        write_valid=0;
        while(!frame_done) begin
            @(posedge clk);#1;
            if(overflow) $fatal(1,"overflow");
            if(result_valid) begin
                if(result_group!=g || frame_index!=0) $fatal(1,"order");
                for(l=0;l<4;l=l+1) begin
                    expected=4*(g*4+l)+96;
                    if($signed(sums_i[l*48+:48])!=expected ||
                       $signed(sums_q[l*48+:48])!=-4) $fatal(1,"sum");
                end
                g=g+1;
            end
            cycles=cycles+1;
            @(negedge clk);
            if(cycles>100) $fatal(1,"timeout");
        end
        if(g!=4) $fatal(1,"missing groups");
        if(cycles>20) $fatal(1,"pipeline throughput regression");
        $display("PASS integrated FIR frontend in %0d cycles",cycles);
        $finish;
    end
endmodule
