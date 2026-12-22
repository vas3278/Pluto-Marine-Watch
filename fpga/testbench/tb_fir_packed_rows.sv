`timescale 1ns/1ps
module tb_fir_packed_rows;
    reg clk=0;
    always #5 clk=~clk;
    reg rst=1,write_valid=0;
    reg [31:0] write_iq;
    wire [2:0] overflow,valid_group,done;
    wire [5:0] group_idx[0:2];
    wire [383:0] sum_i[0:2],sum_q[0:2];
    wire [63:0] frame_tag[0:2];
    for(genvar path=0;path<3;path=path+1) begin: pfb_path
        pmw_fir_frontend #(.BINS(512),.LANES(8),.TAPS(16),.LOW_AREA(path!=0),.COEFF_FILE(path==2 ? "aux.mem" : "fir.mem")) dut(
            .clk(clk),.rst(rst),.write_valid(write_valid),.write_iq(write_iq),
            .overflow(overflow[path]),.result_valid(valid_group[path]),.frame_done(done[path]),
            .result_group(group_idx[path]),.sums_i(sum_i[path]),.sums_q(sum_q[path]),.frame_index(frame_tag[path]));
    end
    integer issued=0,groups_seen=0,i;
    reg expect_row;
    always @(posedge clk) begin
        expect_row=!rst&&pfb_path[0].dut.issue;
        #1;
        if(!rst) begin
            if(overflow!=0||valid_group[0]!==valid_group[1]||valid_group[0]!==valid_group[2]||done[0]!==done[1]||done[0]!==done[2]) $fatal(1,"frontend handshake");
            if(expect_row) begin
                issued=issued+1;
                if(pfb_path[0].dut.coefficients!==pfb_path[1].dut.coefficients ||
                   pfb_path[0].dut.coefficients!==pfb_path[2].dut.coefficients) $fatal(1,"coefficient row mismatch at %0d",issued);
            end
            if(valid_group[0]) begin
                groups_seen=groups_seen+1;
                if({group_idx[0],sum_i[0],sum_q[0],frame_tag[0]}!=={group_idx[1],sum_i[1],sum_q[1],frame_tag[1]})
                    $fatal(1,"signed FIR output mismatch");
                if({group_idx[0],sum_i[0],sum_q[0],frame_tag[0]}!=={group_idx[2],sum_i[2],sum_q[2],frame_tag[2]})
                    $fatal(1,"custom coefficient signed FIR output mismatch");
            end
        end
    end
    initial begin
        repeat(3) @(negedge clk);rst=0;
        for(i=0;i<8192;i=i+1) begin
            write_iq={16'(i*173-32578),16'(i*413+197)};
            write_valid=1;@(negedge clk);
        end
        write_valid=0;
        wait(done[0]);@(negedge clk);
        if(issued!=1024||groups_seen!=64) $fatal(1,"incomplete full-frame coverage");
        $display("PASS packed FIR: 8192 scalar coefficients, 1024 synchronous reads, 64 signed groups same cycle");
        $finish;
    end
    initial begin #200000; $fatal(1,"watchdog"); end
endmodule
