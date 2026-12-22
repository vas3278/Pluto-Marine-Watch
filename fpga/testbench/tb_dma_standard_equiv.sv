`timescale 1ns/1ps
module tb_dma_standard_equiv;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,core_fault=0;
 reg pcm_valid=0,digital_valid=0,metric_valid=0;
 reg [6:0] pcm_channel=0,digital_channel=0,metric_channel=0;
 reg [63:0] pcm_frame=0,digital_frame=0,metric_frame=0;
 reg signed [15:0] pcm_data=0;
 reg signed [23:0] digital_i=0,digital_q=0;
 reg [57:0] block_power_sum=0,noise_power_sum=0;
 reg rx_active=0,event_start=0,event_end=0,gap_detected=0;
 reg page_ready=0;
 reg inject_bad_pcm_frame=0;
 wire [2:0] pcm_ready,digital_ready,sticky_fault,raw_valid,raw_last,raw_ready,page_valid,page_last,page_fault;
 wire [63:0] raw_data[0:2],page_data[0:2];
 wire [7:0] raw_keep[0:2],page_keep[0:2];
 genvar path_idx;
 for(path_idx=0;path_idx<3;path_idx=path_idx+1) begin: transport_path
   pmw_dma_compact_transport #(.CHANNELS(36),.IQ_CHANNELS(36),.DYNAMIC_ROUTES(1),.LOW_AREA(path_idx!=0),.PACKED_DMA(path_idx==2)) transport(
     .pcm_ready(pcm_ready[path_idx]),.digital_ready(digital_ready[path_idx]),
     .sticky_fault(sticky_fault[path_idx]),.m_axis_tdata(raw_data[path_idx]),.m_axis_tkeep(raw_keep[path_idx]),
     .m_axis_tvalid(raw_valid[path_idx]),.m_axis_tlast(raw_last[path_idx]),.m_axis_tready(raw_ready[path_idx]),.*);
   pmw_dma_page_axis page(
     .clk(clk),.rst(rst),.core_fault(sticky_fault[path_idx]),
     .s_axis_tdata(raw_data[path_idx]),.s_axis_tvalid(raw_valid[path_idx]),.s_axis_tlast(raw_last[path_idx]),
     .s_axis_tready(raw_ready[path_idx]),.m_axis_tdata(page_data[path_idx]),.m_axis_tkeep(page_keep[path_idx]),
     .m_axis_tvalid(page_valid[path_idx]),.m_axis_tlast(page_last[path_idx]),.m_axis_tready(page_ready),
     .sticky_fault(page_fault[path_idx]));
 end
 integer cycle_idx=0,raw_blocks=0,page_blocks=0,axis_words=0;
 integer sample_no,route_no,dma_epoch;
 reg input_taken;
 always @(posedge clk) begin
   if(rst) begin cycle_idx=0;raw_blocks=0;page_blocks=0;axis_words=0;input_taken=0;end
   else begin
     cycle_idx=cycle_idx+1;
     input_taken=(pcm_valid&&pcm_ready[0])||(digital_valid&&digital_ready[0]);
     for(integer compare_idx=1;compare_idx<3;compare_idx=compare_idx+1) begin
     if({pcm_ready[0],digital_ready[0],raw_valid[0],raw_ready[0],page_valid[0],sticky_fault[0],page_fault[0]}!==
        {pcm_ready[compare_idx],digital_ready[compare_idx],raw_valid[compare_idx],raw_ready[compare_idx],page_valid[compare_idx],sticky_fault[compare_idx],page_fault[compare_idx]})
       $fatal(1,"Standard transport handshake differs");
     if(raw_valid[0]&&{raw_data[0],raw_last[0],raw_keep[0]}!=={raw_data[compare_idx],raw_last[compare_idx],raw_keep[compare_idx]})
       $fatal(1,"PMW2 mismatch");
     if(page_valid[0]&&{page_data[0],page_last[0],page_keep[0]}!=={page_data[compare_idx],page_last[compare_idx],page_keep[compare_idx]})
       $fatal(1,"PMD1 mismatch");
     end
     if(raw_valid[0]&&raw_ready[0]&&raw_last[0]) raw_blocks=raw_blocks+1;
     if(page_valid[0]&&page_ready) begin
       axis_words=axis_words+1;
       if(page_last[0]) page_blocks=page_blocks+1;
     end
     if((!inject_bad_pcm_frame&&(sticky_fault!=0||page_fault!=0))||cycle_idx>40000) $fatal(1,"fault or timeout");
   end
 end
 always @(negedge clk) page_ready=(cycle_idx%5!=0)&&(cycle_idx%137<109)&&
                            (dma_epoch!=2||cycle_idx%487<347);
 task automatic compare_advance(input [63:0] frame,input four_hops);
   reg [63:0] expected;
   begin
     expected=frame+(four_hops?64'd1024:64'd768);
     if(transport_path[1].transport.advance_standard_pcm_frame(frame,four_hops)!==expected)
       $fatal(1,"PCM timestamp carry mismatch: input=%h, four_hops=%b",frame,four_hops);
   end
 endtask
 integer bit_no,delta,samples_checked=0;
 reg [63:0] base,frame;
 initial begin
   // Carry boundaries for all bit positions, including unaligned bits
   // and the modulo-2^64 wrap. Check both increments at every point.
   for(bit_no=0;bit_no<65;bit_no=bit_no+1) begin
     base=64'd1<<bit_no;
     for(delta=-1025;delta<=1;delta=delta+1) begin
       frame=base+64'(delta);
       compare_advance(frame,0);
       compare_advance(frame,1);
       samples_checked=samples_checked+2;
     end
   end
   $display("PASS segmented PCM frame step: %0d boundary cases",samples_checked);
   for(dma_epoch=0;dma_epoch<3;dma_epoch=dma_epoch+1) begin
     rst=1;repeat(4) @(negedge clk);rst=0;
     for(sample_no=0;sample_no<128;sample_no=sample_no+1) begin
       for(route_no=0;route_no<36;route_no=route_no+1) begin
         pcm_channel=route_no;digital_channel=route_no;
         pcm_frame=(sample_no*25/8)*256;digital_frame=sample_no*256;
         pcm_data=16'(sample_no-route_no*300);
         digital_i=24'(sample_no*313-route_no*491);digital_q=24'(route_no*821-sample_no*147);
         pcm_valid=(dma_epoch==0)||(dma_epoch==2&&route_no%2==0);
         digital_valid=!pcm_valid;
         @(negedge clk);
         while(!input_taken) @(negedge clk);
       end
       pcm_valid=0;digital_valid=0;
       if(sample_no==63) begin
         for(route_no=0;route_no<36;route_no=route_no+1) begin
           metric_valid=1;metric_channel=route_no;metric_frame=sample_no*256;
           block_power_sum=sample_no*64+route_no;noise_power_sum=route_no*111;
           rx_active=1;event_start=(route_no%5==0);@(negedge clk);
         end
         metric_valid=0;event_start=0;
       end
       repeat(17) @(negedge clk);
     end
     while(raw_blocks<180) @(negedge clk);
     repeat(10) @(negedge clk);
     if(raw_blocks!=180||page_blocks!=(dma_epoch==0?1:dma_epoch==1?3:2)) $fatal(1,"wrong number of records/pages");
     $display("PASS Standard DMA 36-route epoch %0d: %0d bit-exact PMW2 records, %0d PMD1 pages (%0d words)",dma_epoch,raw_blocks,page_blocks,axis_words);
   end
   // Fill all 128 metric slots while the page output is stalled. Then
   // drain, push enough to wrap both pointers and compare every valid beat.
   rst=1;repeat(4) @(negedge clk);rst=0;
   force page_ready=0;
   sample_no=0;
   while(transport_path[0].transport.metric_used<128) begin
     metric_valid=1;metric_frame=64'(sample_no);
     block_power_sum=58'(sample_no*93);noise_power_sum=58'(sample_no*17);
     metric_channel=7'(sample_no%36);sample_no=sample_no+1;
     @(negedge clk);
   end
   metric_valid=0;
   release page_ready;
   while(raw_blocks<sample_no) @(negedge clk);
   repeat(16) @(negedge clk);
   for(route_no=0;route_no<64;route_no=route_no+1) begin
     metric_valid=1;metric_frame=64'(sample_no);
     block_power_sum=58'(sample_no*11);noise_power_sum=58'(sample_no*51);
     metric_channel=7'(sample_no%36);sample_no=sample_no+1;
     @(negedge clk);
   end
   metric_valid=0;
   while(raw_blocks<sample_no) @(negedge clk);
   $display("PASS metric FIFO full, drain, and wrap: %0d cycle-exact records",raw_blocks);
   rst=1;repeat(4) @(negedge clk);rst=0;
   inject_bad_pcm_frame=1;
   // The input frame tag remains checked despite dropping the ordinal
   // comparator. Wrong tag on the first beat must be sticky on both paths.
   pcm_channel=0;pcm_frame=256;pcm_valid=1;
   @(negedge clk);pcm_valid=0;
   if(!input_taken||sticky_fault!==3'b111) $fatal(1,"wrong PCM frame was not flagged");
   repeat(3) @(negedge clk);
   if(sticky_fault!==3'b111) $fatal(1,"PCM frame fault was not sticky");
   $display("PASS all three transports retain the PCM frame tag fault");
   $finish;
 end
endmodule
