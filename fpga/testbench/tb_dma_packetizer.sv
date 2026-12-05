module tb_dma_packetizer;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,pcm_valid=0,digital_valid=0,metric_valid=0;
 reg [6:0] pcm_channel=7'd12,digital_channel=7'd90,metric_channel=7'd12;
 reg [63:0] pcm_frame=64'd256,digital_frame=64'd256,metric_frame=64'd256;
 reg signed [15:0] pcm_data=-123;
 reg signed [23:0] digital_i=-456,digital_q=789;
 reg [57:0] block_power_sum=10000,noise_power_sum=100;
 reg rx_active=1,event_start=0,event_end=0,gap_detected=0,core_fault=0;
 reg m_axis_tready=0;
 wire pcm_ready,digital_ready,sticky_fault,m_axis_tvalid,m_axis_tlast;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 pmw_dma_packetizer #(.RECORDS_PER_PACKET(3)) dut(.*);
 integer cycle_idx=0,beat_idx=0,record_count=0,pcm_count=0,digital_count=0,metric_count=0;
 reg [63:0] received_words[0:3];
 reg stalled=0;
 reg [63:0] held_word;
 reg held_last;
 always @(posedge clk) if(!rst) begin
 if(stalled&&(!m_axis_tvalid||m_axis_tdata!==held_word||m_axis_tlast!==held_last))
 $fatal(1,"AXI changed under stall");
 stalled=m_axis_tvalid&&!m_axis_tready;
 held_word=m_axis_tdata;held_last=m_axis_tlast;
 if(m_axis_tvalid&&m_axis_tready) begin
 if(m_axis_tkeep!=8'hff||m_axis_tlast!=(beat_idx==3&&record_count%3==2))
 $fatal(1,"AXI framing");
 received_words[beat_idx]=m_axis_tdata;
 if(beat_idx==3) begin
 if(received_words[0][63:32]!=32'h31574d50||received_words[0][31:24]!=1)
 $fatal(1,"header");
 case(received_words[0][23:16])
 1: begin
 if(received_words[0][15:0]!=16'h0c00||received_words[1]!=256||received_words[2]!=64'hff85||received_words[3]!=0) $fatal(1,"PCM");
 pcm_count=pcm_count+1;end
 2: begin
 if(received_words[0][15:0]!=16'h5a00||received_words[1]!=256||received_words[2]!=64'h0000000315fffe38||received_words[3]!=0) $fatal(1,"IQ");
 digital_count=digital_count+1;end
 3: begin
 if(received_words[0][15:0]!=16'h0c13||received_words[1]!=256||received_words[2]!=10000||received_words[3]!=100) $fatal(1,"metric");
 metric_count=metric_count+1;end
 default:$fatal(1,"unknown record");
 endcase
 record_count=record_count+1;beat_idx=0;
 end else beat_idx=beat_idx+1;
 end
 end
 reg pcm_taken=0,digital_taken=0;
 always @(posedge clk) if(!rst) begin
 pcm_taken=pcm_valid&&pcm_ready;
 digital_taken=digital_valid&&digital_ready;
 end
 initial begin
 repeat(3) @(negedge clk);rst=0;
 pcm_valid=1;digital_valid=1;metric_valid=1;event_start=1;
 while(record_count<3&&cycle_idx<200) begin
 m_axis_tready=(cycle_idx%4!=0);
 @(negedge clk);
 metric_valid=0;event_start=0;
 if(pcm_taken) pcm_valid=0;
 if(digital_taken) digital_valid=0;
 cycle_idx=cycle_idx+1;
 end
 if(record_count!=3||pcm_count!=1||digital_count!=1||metric_count!=1||sticky_fault) $fatal(1,"counts");
 m_axis_tready=0;metric_valid=1;
 repeat(131) @(negedge clk);
 if(!sticky_fault) $fatal(1,"metric overflow not reported");
 $display("PASS DMA PCM/IQ/metric framing, AXI stalls and sticky overflow");
 $finish;
 end
endmodule
