module tb_phase_scale;
    reg signed [47:0] value;
    wire signed [23:0] scaled;
    wire saturated;
    pmw_phase_scale #(.SHIFT(2)) dut(.*);
    task check(input signed [47:0] v,input signed [23:0] e,input s);
        begin
            value=v;#1;
            if(scaled!==e || saturated!==s) $fatal(1,"scale mismatch");
        end
    endtask
    initial begin
        check(0,0,0);check(1,0,0);check(2,1,0);
        check(-1,0,0);check(-2,-1,0);check(-6,-2,0);
        check(33554428,8388607,0);check(33554430,8388607,1);
        check(-33554432,-8388608,0);check(-33554434,-8388608,1);
        check(-48'sd140737488355328,-8388608,1);
        $display("PASS phase scaling");$finish;
    end
endmodule
