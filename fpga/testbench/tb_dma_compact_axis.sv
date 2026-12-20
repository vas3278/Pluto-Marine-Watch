module tb_dma_compact_axis;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,pcm_valid=0,iq_valid=0,metric_valid=0,m_axis_tready=0;
 reg [6:0] pcm_channel=12,iq_channel=90,metric_channel=12;
 reg [63:0] pcm_start=32,iq_start=64,metric_frame=128*499;
 reg [511:0] pcm_data;
 reg [1535:0] iq_data;
 reg [4:0] metric_flags=19;
 reg [57:0] metric_power=10000,metric_noise=100;
 wire pcm_ready,iq_ready,metric_ready,m_axis_tvalid,m_axis_tlast;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 pmw_dma_compact_axis dut(.*);
 wire alt_pcm_ready,alt_iq_ready,alt_metric_ready,alt_valid,alt_last;
 wire [63:0] alt_data;
 wire [7:0] alt_keep;
 pmw_dma_compact_axis #(.LOW_AREA(1)) alt(
 .pcm_ready(alt_pcm_ready),.iq_ready(alt_iq_ready),.metric_ready(alt_metric_ready),
 .m_axis_tvalid(alt_valid),.m_axis_tlast(alt_last),.m_axis_tdata(alt_data),.m_axis_tkeep(alt_keep),.*);
 always @(posedge clk) if(!rst) begin
 if({alt_pcm_ready,alt_iq_ready,alt_metric_ready,alt_valid}!=={pcm_ready,iq_ready,metric_ready,m_axis_tvalid})
   $fatal(1,"low-area DMA handshake mismatch");
 if(m_axis_tvalid&&{alt_last,alt_data,alt_keep}!=={m_axis_tlast,m_axis_tdata,m_axis_tkeep})
   $fatal(1,"low-area DMA data mismatch");
 end
 integer cycle_idx=0,beat_idx=0,total_beats=0,record_idx=0,sample_idx,fd,octet_idx;
 reg pcm_taken=0,iq_taken=0,metric_taken=0,stalled=0;
 reg [63:0] held_word,expected_word;
 reg held_last,expected_last;
 always @(posedge clk) if(!rst) begin
 pcm_taken=pcm_ready&&pcm_valid; iq_taken=iq_ready&&iq_valid; metric_taken=metric_ready&&metric_valid;
 if(stalled&&(!m_axis_tvalid||m_axis_tdata!==held_word||m_axis_tlast!==held_last)) $fatal(1,"AXI stall");
 stalled=m_axis_tvalid&&!m_axis_tready;held_word=m_axis_tdata;held_last=m_axis_tlast;
 if(m_axis_tvalid&&m_axis_tready) begin
 case(record_idx)
 0: begin
 case(beat_idx)
 0:expected_word=64'h13010c0332574d50;
 1:expected_word=metric_frame;
 2:expected_word=10000;
 3:expected_word=100;
 endcase
 expected_last=beat_idx==3;
 end
 1:begin
 expected_word=beat_idx==0?64'h00200c0132574d50:beat_idx==1?pcm_start:pcm_data[(beat_idx-2)*64+:64];
 expected_last=beat_idx==9;
 end
 2:begin
 expected_word=beat_idx==0?64'h00205a0232574d50:beat_idx==1?iq_start:iq_data[(beat_idx-2)*64+:64];
 expected_last=beat_idx==25;
 end
 default:$fatal(1,"extra record");
 endcase
 if(m_axis_tdata!==expected_word||m_axis_tlast!==expected_last||m_axis_tkeep!=8'hff) $fatal(1,"compact beat mismatch");
 for(octet_idx=0;octet_idx<8;octet_idx=octet_idx+1) $fwrite(fd,"%c",m_axis_tdata[octet_idx*8+:8]);
 total_beats=total_beats+1;
 if(expected_last) begin record_idx=record_idx+1;beat_idx=0;end
 else beat_idx=beat_idx+1;
 end
 end
 initial begin
 fd=$fopen("compact_rtl.bin","wb");
 if(!fd) $fatal(1,"open output");
 for(sample_idx=0;sample_idx<32;sample_idx=sample_idx+1) begin
 pcm_data[sample_idx*16+:16]=16'(sample_idx-16);
 iq_data[sample_idx*48+:24]=24'(sample_idx-16);
 iq_data[sample_idx*48+24+:24]=24'(1000-sample_idx);
 end
 repeat(3) @(negedge clk);rst=0;
 pcm_valid=1;iq_valid=1;metric_valid=1;
 while(record_idx<3&&cycle_idx<300) begin
 m_axis_tready=cycle_idx%4!=0;
 @(negedge clk);
 if(pcm_taken) pcm_valid=0;
 if(iq_taken) iq_valid=0;
 if(metric_taken) metric_valid=0;
 cycle_idx=cycle_idx+1;
 end
 if(record_idx!=3||total_beats!=40) $fatal(1,"compact totals");
 $fclose(fd);
 $display("PASS compact AXI 320 bytes, all types and backpressure");
 $finish;
 end
endmodule
