module tb_bit_reverse;
    reg [8:0] address;
    wire [8:0] reversed,restored;
    pmw_bit_reverse dut(.*);
    pmw_bit_reverse inverse(.address(reversed),.reversed(restored));
    integer n,j,e;
    initial begin
        for(n=0;n<512;n=n+1) begin
            address=n;e=0;
            for(j=0;j<9;j=j+1) e=(e<<1)|((n>>j)&1);
            #1;
            if(reversed!=e || restored!=address) $fatal(1,"bit reversal");
        end
        $display("PASS bit reversal");$finish;
    end
endmodule
