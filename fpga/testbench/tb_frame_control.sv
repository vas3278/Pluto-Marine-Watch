module tb_frame_control;
    reg clk=0;always #5 clk=~clk;
    reg rst=1,write_valid=0,worker_busy=0;
    wire start,overflow;
    wire [5:0] frame_base;
    wire [63:0] frame_index;
    pmw_frame_control #(.TAPS(32),.HOP(8),.DEPTH(64)) dut(.*);
    integer n,frames=0;
    initial begin
        repeat(2) @(negedge clk);rst=0;write_valid=1;
        for(n=0;n<100;n=n+1) begin
            @(posedge clk);#1;
            if(start) begin
                if(frame_index!=frames*8 || frame_base!=(frames*8)%64)
                    $fatal(1,"frame index");
                frames=frames+1;
            end
            @(negedge clk);
        end
        if(frames!=9 || overflow) $fatal(1,"normal admission");
        worker_busy=1;
        repeat(80) @(negedge clk);
        if(!overflow || start) $fatal(1,"missing overflow");
        worker_busy=0;
        repeat(5) @(negedge clk);
        if(start || !overflow) $fatal(1,"overflow not sticky");
        $display("PASS frame admission and overflow");
        $finish;
    end
endmodule
