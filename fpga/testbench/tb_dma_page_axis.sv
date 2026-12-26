module tb_dma_page_axis;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,core_fault=0,s_axis_tvalid=0,s_axis_tlast=0,m_axis_tready=0;
 reg [63:0] s_axis_tdata=0;
 wire s_axis_tready,m_axis_tvalid,m_axis_tlast,sticky_fault;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 pmw_dma_page_axis #(.PAGE_WORDS(8)) dut(.*);
 integer sent_count=0,received_count=0,cycle_idx=0,octet_idx,fd;
 reg accepted=0,stalled=0;
 reg [63:0] held_word,expected_word;
 reg held_last;
 always @(posedge clk) if(!rst) begin
 accepted=s_axis_tvalid&&s_axis_tready;
 if(stalled&&(!m_axis_tvalid||m_axis_tdata!==held_word||m_axis_tlast!==held_last))
 $fatal(1,"page changed during stall");
 stalled=m_axis_tvalid&&!m_axis_tready;held_word=m_axis_tdata;held_last=m_axis_tlast;
 if(m_axis_tvalid&&m_axis_tready) begin
 case(received_count%8)
 0:expected_word=64'h0000000131444d50;
 1:expected_word=received_count/8;
 7:expected_word=received_count/8==2?1:0;
 default:expected_word=received_count/8*5+received_count%8-2;
 endcase
 if(m_axis_tdata!==expected_word||m_axis_tlast!==(received_count%8==7)||m_axis_tkeep!=8'hff) $fatal(1,"page mismatch");
 for(octet_idx=0;octet_idx<8;octet_idx=octet_idx+1) $fwrite(fd,"%c",m_axis_tdata[octet_idx*8+:8]);
 received_count=received_count+1;
 end
 end
 initial begin
 fd=$fopen("dma_pages_rtl.bin","wb");
 if(!fd) $fatal(1,"capture");
 // DMA may be ready while the producer is still held in reset.
 m_axis_tready=1;s_axis_tvalid=1;
 repeat(3) begin
   @(negedge clk);
   if(m_axis_tvalid||m_axis_tlast||s_axis_tready) $fatal(1,"handshake leaked during reset");
 end
 rst=0;s_axis_tvalid=0;m_axis_tready=0;
 while(received_count<24&&cycle_idx<300) begin
 s_axis_tvalid=sent_count<15;
 s_axis_tdata=sent_count;
 s_axis_tlast=sent_count%4==3;
 core_fault=sent_count>=10;
 m_axis_tready=cycle_idx%4!=0;
 @(negedge clk);
 if(accepted) sent_count=sent_count+1;
 cycle_idx=cycle_idx+1;
 end
 if(sent_count!=15||received_count!=24||!sticky_fault) $fatal(1,"page totals");
 $fclose(fd);$display("PASS DMA pages framing, stalls, sequence and fault trailer");$finish;
 end
endmodule
