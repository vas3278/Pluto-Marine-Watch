module tb_phase_scale;
    reg signed [47:0] value;
    wire signed [23:0] scaled;
    wire saturated;
    pmw_phase_scale #(.SHIFT(2)) dut(.*);
    wire signed [48:0] full_result [0:47];
    wire [47:0] full_saturated,narrow_saturated;
    wire signed [48:0] narrow_result [0:47];
    genvar shift_idx;
    for(shift_idx=0;shift_idx<48;shift_idx=shift_idx+1) begin: all_shifts
        pmw_phase_scale #(.SHIFT(shift_idx),.WIDTH(49)) phase_scale_full(
            .value(value),.scaled(full_result[shift_idx]),.saturated(full_saturated[shift_idx]));
        pmw_phase_scale #(.SHIFT(shift_idx),.WIDTH(49),.REDUCED_CARRY(1)) phase_scale_reduced(
            .value(value),.scaled(narrow_result[shift_idx]),.saturated(narrow_saturated[shift_idx]));
    end
    integer case_idx,test_shift;
    reg [63:0] random_state=64'h1707523cffd3128b;
    reg signed [63:0] test_value, ref_value, ref_magnitude;
    task check_all(input signed [47:0] selected_value);
        begin
            value=selected_value; #1;
            test_value=selected_value;
            ref_magnitude=test_value<0?-test_value:test_value;
            for(test_shift=0;test_shift<48;test_shift=test_shift+1) begin
                ref_value=test_shift==0?ref_magnitude:
                          (ref_magnitude+(64'sd1<<(test_shift-1)))>>>test_shift;
                if(test_value<0) ref_value=-ref_value;
                if(full_result[test_shift]!==ref_value[48:0] || full_saturated[test_shift]!==1'b0 ||
                   narrow_result[test_shift]!==ref_value[48:0] || narrow_saturated[test_shift]!==1'b0)
                    $fatal(1,"rounding mismatch shift=%0d value=%0d",test_shift,test_value);
            end
        end
    endtask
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
        check_all(-48'sd140737488355328);check_all(48'sd140737488355327);
        for(case_idx=0;case_idx<47;case_idx=case_idx+1) begin
            check_all(48'sd1<<case_idx);
            check_all(-(48'sd1<<case_idx));
            check_all((48'sd1<<case_idx)-1);
            check_all(-(48'sd1<<case_idx)+1);
        end
        for(case_idx=0;case_idx<2048;case_idx=case_idx+1) begin
            random_state={random_state[62:0],random_state[63]^random_state[62]^random_state[60]^random_state[59]};
            check_all(random_state[47:0]);
        end
        $display("PASS phase scaling: all 48 shifts, 2238 vectors and explicit saturation");$finish;
    end
endmodule
