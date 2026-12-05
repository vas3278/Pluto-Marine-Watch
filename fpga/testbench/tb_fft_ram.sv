module tb_fft_ram;
    reg clk=0;always #5 clk=~clk;
    reg en_a=0,we_a=0,en_b=0,we_b=0;
    reg [6:0] addr_a,addr_b;
    reg [47:0] din_a,din_b;
    wire [47:0] dout_a,dout_b;
    pmw_fft_ram dut(.*);
    integer k;
    initial begin
        @(negedge clk);
        en_a=1;en_b=1;we_a=1;we_b=1;
        for(k=0;k<64;k=k+1) begin
            addr_a=k;addr_b=k+64;din_a=48'h123400000000+k;din_b=48'habcd00000000+k;
            @(negedge clk);
        end
        we_a=0;we_b=0;
        for(k=0;k<64;k=k+1) begin
            addr_a=k+64;addr_b=k;
            @(posedge clk);#1;
            if(dout_a!==48'habcd00000000+k || dout_b!==48'h123400000000+k)
                $fatal(1,"dual port mismatch");
            @(negedge clk);
        end
        $display("PASS FFT RAM");$finish;
    end
endmodule
