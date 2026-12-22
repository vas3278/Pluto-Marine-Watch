`timescale 1ns/1ps
module tb_fir_mac_stream #(parameter integer USE_XILINX_DSP=0);
    reg clk=0; always #5 clk=~clk;
    reg rst=1,in_valid=0,first=0,last=0;
    reg signed [15:0] sample_i,sample_q,coefficient;
    wire ref_valid,new_valid;
    wire signed [47:0] ref_i,ref_q,new_i,new_q;
    pmw_fir_mac reference(.clk(clk),.rst(rst),.in_valid(in_valid),.first(first),.last(last),
       .sample_i(sample_i),.sample_q(sample_q),.coefficient(coefficient),
       .out_valid(ref_valid),.sum_i(ref_i),.sum_q(ref_q));
    pmw_fir_mac_stream #(.TAPS(16),.USE_XILINX_DSP(USE_XILINX_DSP)) candidate(.clk(clk),.rst(rst),.in_valid(in_valid),.first(first),.last(last),
       .sample_i(sample_i),.sample_q(sample_q),.coefficient(coefficient),
       .out_valid(new_valid),.sum_i(new_i),.sum_q(new_q));
    integer checked=0,vector_idx,tap_idx,seed=32'h4a85cd7a;
    reg reset_once;
    always @(posedge clk) begin
        #1;
        if(ref_valid!==new_valid) $fatal(1,"valid cycle differs");
        if(ref_valid) begin
            if(ref_i!==new_i || ref_q!==new_q) $fatal(1,"sum differs");
            checked=checked+1;
        end
    end
    initial begin
        repeat(12) @(negedge clk);rst=0;
        for(vector_idx=0;vector_idx<8192;vector_idx=vector_idx+1) begin
            reset_once=0;
            for(tap_idx=0;tap_idx<16;tap_idx=tap_idx+1) begin
                if(vector_idx>2 && ($random(seed)&7)==0) begin
                    in_valid=0;@(negedge clk);
                end
                if(vector_idx%512==511 && tap_idx==8 && !reset_once) begin
                    reset_once=1;
                    rst=1;in_valid=0;@(negedge clk);rst=0;
                    // Re-start the valid group after reset; no incomplete output.
                    tap_idx=0;
                end
                in_valid=1;first=(tap_idx==0);last=(tap_idx==15);
                if(vector_idx==0) begin sample_i=-32768;sample_q=-32768;coefficient=-32768;end
                else if(vector_idx==1) begin sample_i=32767;sample_q=-32768;coefficient=-32768;end
                else if(vector_idx==2) begin sample_i=-32768;sample_q=32767;coefficient=32767;end
                else begin sample_i=$random(seed);sample_q=$random(seed);coefficient=$random(seed);end
                @(negedge clk);
            end
        end
        in_valid=0;repeat(2) @(negedge clk);
        if(checked!=8192) $fatal(1,"missing output %0d",checked);
        $display("PASS stream MAC: %0d exact complex sums",checked);
        $finish;
    end
endmodule
