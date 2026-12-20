`timescale 1ns/1ps
// Real ADC cadence, independent clock phase, fixed 8192-byte DMA pages.
module tb_receiver_e2e;
 parameter integer N=256,FRAMES=544;
 localparam integer SAMPLES=16*N+(FRAMES-1)*(N/2);
 `include "marine_params.vh"
 `include "receiver_params.vh"
 reg clk=0,adc_clk=0,epoch_reset=0,adc_enable=0,adc_valid=0,m_axis_tready=0;
 always #5 clk=~clk;
 // ADC clock 25.6 MHz; valid every 2 (standard) or 4 (compact) edges.
 // Use exact rational period in picoseconds to keep frame cadence ~2000 core clocks.

 initial begin #2.137; forever #19.53125 adc_clk=~adc_clk;end
 reg [31:0] adc_iq=0;
 wire adc_armed,adc_full,adc_overflow,fault;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 wire m_axis_tvalid,m_axis_tlast;
 pmw_receiver_cdc #(.N(N),.SHIFT(PHASE_SHIFT),.MASK(MARINE_MASK),.IQ_CHANNELS(TEST_DIGITAL_COUNT),
 .DIGITAL_MASK(TEST_DIGITAL_MASK),.DIGITAL_IDS(TEST_DIGITAL_IDS),
 .COEFF_FILE("marine.mem"),.TWIDDLE_FILE("marine_twiddle.mem")) dut(.route_count(8'd0),.route_lookup_id(),.route_lookup_bin({$clog2(N){1'b0}}),.route_lookup_valid(1'b0),.route_lookup_digital(1'b0),.*);
 integer fi,fd,rc,ii,qq,sent=0,adc_ticks=0,cycles=0,words=0,pages=0,octet_idx;
 integer pcm_count=0,digital_count=0,metric_count=0;
 integer monitor_fd;
 reg [31:0] prng=32'h4a53d128;
 reg stalled=0;
 reg [63:0] held;
 reg held_last;
 always @(negedge clk) begin
   prng={prng[30:0],prng[31]^prng[21]^prng[1]^prng[0]};
   m_axis_tready=!epoch_reset && (prng[3:0]!=0) && (cycles%401<370);
 end
 always @(posedge clk) if(!dut.rst) begin
   cycles=cycles+1;
   if(fault) begin
     $display("FAULT cycle=%0d ADC=%b PFB=%b voice=%b timestamp=%b PCM=%b IQ=%b metric=%b page=%b",
       cycles,adc_overflow,dut.receiver_inst.core_inst.pfb_fault,dut.receiver_inst.core_inst.voice_fault,
       dut.receiver_inst.transport_inst.timestamp_fault,dut.receiver_inst.transport_inst.pcm_fault,
       dut.receiver_inst.transport_inst.iq_fault,dut.receiver_inst.transport_inst.metric_overflow,dut.receiver_inst.page_fault);
     $display("PFB overflow=%b overlap=%b backend=%b frame=%0d PCM frame=%0d channel=%0d IQ frame=%0d",
       dut.receiver_inst.core_inst.core_inst.overflow,dut.receiver_inst.core_inst.core_inst.overlap,
       dut.receiver_inst.core_inst.core_inst.backend_error,dut.receiver_inst.core_inst.sample_frame,
       dut.receiver_inst.pcm_frame,dut.receiver_inst.pcm_channel,dut.receiver_inst.digital_frame);
     $fatal(1,"receiver fault at cycle %0d",cycles);
   end
   if(stalled&&(!m_axis_tvalid||m_axis_tdata!==held||m_axis_tlast!==held_last))
     $fatal(1,"DMA unstable under stall");
   stalled=m_axis_tvalid&&!m_axis_tready;held=m_axis_tdata;held_last=m_axis_tlast;
   if(m_axis_tvalid&&m_axis_tready) begin
     if(m_axis_tkeep!==8'hff || m_axis_tlast!==(words%1024==1023)) $fatal(1,"DMA framing");
     for(octet_idx=0;octet_idx<8;octet_idx=octet_idx+1) $fwrite(fd,"%c",m_axis_tdata[octet_idx*8+:8]);
     words=words+1;
     if(m_axis_tlast) pages=pages+1;
   end
   if(dut.receiver_inst.pcm_valid&&dut.receiver_inst.pcm_ready) begin
     $fdisplay(monitor_fd,"1 %0d %0d %0d 0 0",dut.receiver_inst.pcm_channel,dut.receiver_inst.pcm_frame,$signed(dut.receiver_inst.pcm_data));
     pcm_count=pcm_count+1;
   end
   if(dut.receiver_inst.digital_valid&&dut.receiver_inst.digital_ready) begin
     $fdisplay(monitor_fd,"2 %0d %0d %0d %0d 0",dut.receiver_inst.digital_channel,dut.receiver_inst.digital_frame,$signed(dut.receiver_inst.digital_i),$signed(dut.receiver_inst.digital_q));
     digital_count=digital_count+1;
   end
   if(dut.receiver_inst.metric_valid||dut.receiver_inst.event_start||dut.receiver_inst.event_end||dut.receiver_inst.gap_detected) begin
     $fdisplay(monitor_fd,"3 %0d %0d %0d %0d %0d",dut.receiver_inst.metric_channel,dut.receiver_inst.metric_frame,
       dut.receiver_inst.metric_valid?dut.receiver_inst.block_power_sum:58'd0,
       dut.receiver_inst.metric_valid?dut.receiver_inst.noise_power_sum:58'd0,
       {dut.receiver_inst.metric_valid,dut.receiver_inst.gap_detected,dut.receiver_inst.event_end,dut.receiver_inst.event_start,dut.receiver_inst.rx_active});
     metric_count=metric_count+1;
   end
 end
 initial begin
   fi=$fopen("e2e_iq.txt","r");fd=$fopen("e2e_pages.bin","wb");
   monitor_fd=$fopen("e2e_monitor.txt","w");
   if(!fi||!fd||!monitor_fd) $fatal(1,"capture open");
   #1;epoch_reset=1;
   repeat(8) @(negedge adc_clk);epoch_reset=0;
   repeat(8) @(negedge adc_clk);adc_enable=1;
   wait(adc_armed);
   while(sent<SAMPLES) begin
     @(negedge adc_clk);adc_valid=0;
     if(adc_ticks%(1024/N)==0) begin
       rc=$fscanf(fi,"%d %d",ii,qq);
       if(rc!=2||adc_full) $fatal(1,"ADC input");
       adc_iq={qq[15:0],ii[15:0]};adc_valid=1;sent=sent+1;
     end
     adc_ticks=adc_ticks+1;
   end
   @(negedge adc_clk);adc_valid=0;
   repeat(12000) @(negedge clk);
   if(fault||adc_overflow||digital_count!=FRAMES*TEST_DIGITAL_COUNT||
      pcm_count!=(MARINE_COUNT-TEST_DIGITAL_COUNT)*((FRAMES*8+24)/25)||
      metric_count!=MARINE_COUNT*(FRAMES/500)||pages<1)
     $fatal(1,"E2E totals PCM=%0d IQ=%0d metrics=%0d pages=%0d",pcm_count,digital_count,metric_count,pages);
   $fclose(fi);$fclose(fd);$fclose(monitor_fd);
   $display("PASS ADC-to-DMA N=%0d frames=%0d PCM=%0d IQ=%0d metrics=%0d full_pages=%0d trailing_words=%0d",N,FRAMES,pcm_count,digital_count,metric_count,pages,words%1024);
   $finish;
 end
 initial begin #20000000; $fatal(1,"E2E timeout");end
endmodule
