module tb_iq_axis;
 reg clk=0;always #5 clk=~clk;
 reg rst=1,valid=0,m_axis_tready=0;
 wire ready,m_axis_tvalid,m_axis_tlast;
 reg [8:0] bin;
 reg [63:0] frame_index;
 reg signed [23:0] iq_i,iq_q;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 pmw_iq_axis dut(.*);
 integer sent=0,received=0,cycle=0,idx;
 reg [63:0] expected,held;
 reg stalled=0,held_last;
 initial begin
 repeat(2) @(negedge clk);rst=0;
 while(received<512) begin
 valid=sent<256;
 bin=sent;frame_index=64'h100000000+sent*128;
 iq_i=-sent-1;iq_q=sent+1;
 m_axis_tready=(cycle%7>2);#1;
 if(stalled&&(!m_axis_tvalid||m_axis_tdata!==held||m_axis_tlast!==held_last))
 $fatal(1,"unstable stalled AXI output");
 stalled=m_axis_tvalid&&!m_axis_tready;held=m_axis_tdata;held_last=m_axis_tlast;
 if(valid&&ready) sent=sent+1;
 if(m_axis_tvalid&&m_axis_tready) begin
 idx=received/2;
 if(received%2==0) expected=64'h100000000+idx*128;
 else begin
 expected=0;expected[56:48]=idx;
 expected[47:24]=idx+1;expected[23:0]=-idx-1;
 end
 if(m_axis_tdata!==expected||m_axis_tlast!==(received%2==1)||m_axis_tkeep!==8'hff)
 $fatal(1,"AXI data mismatch beat %0d",received);
 received=received+1;
 end
 @(negedge clk);cycle=cycle+1;
 if(cycle>2000) $fatal(1,"timeout");
 end
 if(sent!=256) $fatal(1,"record count");
 $display("PASS IQ AXI 256 records with stalls");$finish;
 end
endmodule
