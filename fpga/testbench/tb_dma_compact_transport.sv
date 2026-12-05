module tb_dma_compact_transport;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,core_fault=0,pcm_valid=0,digital_valid=0,metric_valid=0;
 reg [6:0] pcm_channel=0,digital_channel=1,metric_channel=0;
 reg [63:0] pcm_frame=0,digital_frame=0,metric_frame=0;
 reg signed [15:0] pcm_data=0;
 reg signed [23:0] digital_i=0,digital_q=0;
 reg [57:0] block_power_sum=1000,noise_power_sum=100;
 reg rx_active=0,event_start=0,event_end=0,gap_detected=0;
 reg m_axis_tready=0;
 wire pcm_ready,digital_ready,sticky_fault,m_axis_tvalid,m_axis_tlast;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 pmw_dma_compact_transport #(.CHANNELS(4),.IQ_CHANNELS(2),.HOP(128),.DIGITAL_IDS(4'b1010)) dut(.*);
 integer pcm_sent=0,iq_sent=0,metric_sent=0,cycle_idx=0,record_count=0,octet_idx,fd;
 reg pcm_taken=0,iq_taken=0,stalled=0;
 reg [63:0] held_word;
 reg held_last;
 always @(posedge clk) if(!rst) begin
 pcm_taken=pcm_valid&&pcm_ready;
 iq_taken=digital_valid&&digital_ready;
 if(sticky_fault) $fatal(1,"unexpected transport fault");
 if(stalled&&(!m_axis_tvalid||m_axis_tdata!==held_word||m_axis_tlast!==held_last)) $fatal(1,"stall");
 stalled=m_axis_tvalid&&!m_axis_tready;held_word=m_axis_tdata;held_last=m_axis_tlast;
 if(m_axis_tvalid&&m_axis_tready) begin
 if(m_axis_tkeep!=8'hff) $fatal(1,"keep");
 for(octet_idx=0;octet_idx<8;octet_idx=octet_idx+1) $fwrite(fd,"%c",m_axis_tdata[octet_idx*8+:8]);
 if(m_axis_tlast) record_count=record_count+1;
 end
 end
 initial begin
 fd=$fopen("compact_transport.bin","wb");
 if(!fd) $fatal(1,"capture");
 repeat(3) @(negedge clk);rst=0;
 while(record_count<20&&cycle_idx<5000) begin
 pcm_valid=pcm_sent<256;pcm_channel=2*(pcm_sent%2);
 pcm_frame=((pcm_sent/2*25+7)/8)*128;pcm_data=pcm_channel*1000+pcm_sent/2-64;
 digital_valid=iq_sent<256;digital_channel=1+2*(iq_sent%2);
 digital_frame=(iq_sent/2)*128;digital_i=digital_channel*1000+iq_sent/2;digital_q=-digital_i;
 metric_valid=metric_sent<4;metric_channel=2*(metric_sent%2);
 metric_frame=(metric_sent/2*500+499)*128;block_power_sum=1000+metric_sent;
 rx_active=metric_sent>=2;event_start=metric_valid&&rx_active;
 m_axis_tready=cycle_idx>80&&cycle_idx%5!=0;
 @(negedge clk);
 if(pcm_taken) pcm_sent=pcm_sent+1;
 if(iq_taken) iq_sent=iq_sent+1;
 if(metric_valid) metric_sent=metric_sent+1;
 cycle_idx=cycle_idx+1;
 end
 if(record_count!=20||pcm_sent!=256||iq_sent!=256||metric_sent!=4||sticky_fault) $fatal(1,"transport totals");
 $fclose(fd);$display("PASS compact transport 512 samples and 4 metrics");$finish;
 end
endmodule
