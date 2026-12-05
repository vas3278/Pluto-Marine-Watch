module tb_iq_ring;
    reg clk=0;always #5 clk=~clk;
    reg rst=1,write_valid=0,read_valid=0;
    reg [31:0] write_iq;
    reg [5:0] read_base;
    wire [5:0] write_pointer;
    wire result_valid;
    wire [63:0] samples_i,samples_q;
    pmw_iq_ring #(.DEPTH(64),.LANES(4)) dut(.*);
    integer n,b,expected;
    initial begin
        repeat(2) @(negedge clk);rst=0;
        for(n=0;n<80;n=n+1) begin
            write_valid=1;write_iq={16'h1234,n[15:0]};
            @(negedge clk);
        end
        write_valid=0;
        if(write_pointer!=16) $fatal(1,"wrap");
        for(n=0;n<64;n=n+4) begin
            read_valid=1;read_base=n;
            @(posedge clk);#1;
            if(!result_valid) $fatal(1,"valid");
            for(b=0;b<4;b=b+1) begin
                expected=n+b+(n<16?64:0);
                if(samples_i[b*16+:16]!=expected ||
                   samples_q[b*16+:16]!=16'h1234) $fatal(1,"bank data");
            end
            @(negedge clk);
        end
        read_valid=0;
        @(posedge clk);#1;
        if(result_valid) $fatal(1,"unexpected valid");
        $display("PASS IQ ring wrap and banks");
        $finish;
    end
endmodule
