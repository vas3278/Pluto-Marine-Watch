`timescale 1ns/1ps
module tb_standard_epochs;
 parameter real CORE_PERIOD_NS=10.0;
 parameter integer REQUIRE_PAGES=1;
 reg clk=0; always #(CORE_PERIOD_NS/2.0) clk=~clk;
 reg rst=1;
 reg [4:0] s_axi_awaddr=0,s_axi_araddr=0;
 reg s_axi_awvalid=0,s_axi_wvalid=0,s_axi_bready=0,s_axi_arvalid=0,s_axi_rready=0;
 reg [31:0] s_axi_wdata=0;
 reg [3:0] s_axi_wstrb=0;
 wire s_axi_awready,s_axi_wready,s_axi_bvalid,s_axi_arready,s_axi_rvalid;
 wire [1:0] s_axi_bresp,s_axi_rresp;
 wire [31:0] s_axi_rdata,epoch_count;
 reg adc_clk=0,adc_valid=0,m_axis_tready=0;
 initial begin #2.137; forever #19.53125 adc_clk=~adc_clk;end
 reg [31:0] adc_iq=0;
 wire adc_armed,adc_full,adc_overflow,fault;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 wire m_axis_tvalid,m_axis_tlast;
 parameter integer FRAMES=544;
 parameter integer CAPACITY=36;
 localparam integer N=512,SAMPLES=16*N+(FRAMES-1)*(N/2);
 `include "standard_epoch_params.vh"
 pmw_receiver_controlled #(.N(N),.SHIFT(PHASE_SHIFT),.CHANNELS(CAPACITY),.IQ_CHANNELS(CAPACITY),
 .DYNAMIC_ROUTES(1),.COEFF_FILE("standard_epoch_fir.mem"),.TWIDDLE_FILE("standard_epoch_twiddle.mem"),
 .AUDIO_FILE("standard_epoch_audio.mem")) dut(.*);
 task send_aw(input [4:0] addr_arg);
 begin
   @(negedge clk);s_axi_awaddr=addr_arg;s_axi_awvalid=1;
   @(posedge clk);while(!s_axi_awready) @(posedge clk);
   @(negedge clk);s_axi_awvalid=0;
 end endtask
 task send_w(input [31:0] data_arg,input [3:0] strobe_arg);
 begin
   @(negedge clk);s_axi_wdata=data_arg;s_axi_wstrb=strobe_arg;s_axi_wvalid=1;
   @(posedge clk);while(!s_axi_wready) @(posedge clk);
   @(negedge clk);s_axi_wvalid=0;
 end endtask
 task write_reg(input [4:0] addr_arg,input [31:0] data_arg,input [3:0] strobe_arg,input [1:0] resp_arg,input reverse_order);
 begin
   if(reverse_order) begin send_w(data_arg,strobe_arg);repeat(3) @(negedge clk);send_aw(addr_arg);end
   else begin send_aw(addr_arg);repeat(3) @(negedge clk);send_w(data_arg,strobe_arg);end
   while(!s_axi_bvalid) @(negedge clk);
   repeat(4) begin
     if(!s_axi_bvalid || s_axi_bresp!==resp_arg || s_axi_awready || s_axi_wready) $fatal(1,"write response stall");
     @(negedge clk);
   end
   s_axi_bready=1;@(negedge clk);s_axi_bready=0;
 end endtask
 task read_reg(input [4:0] addr_arg,input [31:0] expect_data,input [1:0] resp_arg);
 begin
   @(negedge clk);s_axi_araddr=addr_arg;s_axi_arvalid=1;
   @(posedge clk);while(!s_axi_arready) @(posedge clk);
   @(negedge clk);s_axi_arvalid=0;s_axi_araddr=5'h1f;
   repeat(4) begin
     if(!s_axi_rvalid || s_axi_rdata!==expect_data || s_axi_rresp!==resp_arg || s_axi_arready) $fatal(1,"read response stall");
     @(negedge clk);
   end
   s_axi_rready=1;@(negedge clk);s_axi_rready=0;
 end endtask
 integer fi,fd,rc,ii,qq,sent=0,adc_ticks=0,cycles=0,words=0,pages=0,octet_idx;
 integer pcm_count=0,digital_count=0,metric_count=0;
 integer monitor_fd;
 reg capturing=0;
 reg [31:0] prng=32'h4a53d128;
 reg stalled=0;
 reg [63:0] held;
 reg held_last;
 always @(negedge clk) begin
   prng={prng[30:0],prng[31]^prng[21]^prng[1]^prng[0]};
   m_axis_tready=capturing && (prng[3:0]!=0) && (cycles%401<370);
 end
 always @(posedge clk) if(capturing&&!dut.receiver_inst.rst) begin
   cycles=cycles+1;
   if(fault) begin
     $display("FAULT cycle=%0d ADC=%b PFB=%b voice=%b timestamp=%b PCM=%b IQ=%b metric=%b page=%b",
       cycles,adc_overflow,dut.receiver_inst.receiver_inst.core_inst.pfb_fault,dut.receiver_inst.receiver_inst.core_inst.voice_fault,
       dut.receiver_inst.receiver_inst.transport_inst.timestamp_fault,dut.receiver_inst.receiver_inst.transport_inst.pcm_fault,
       dut.receiver_inst.receiver_inst.transport_inst.iq_fault,dut.receiver_inst.receiver_inst.transport_inst.metric_overflow,dut.receiver_inst.receiver_inst.page_fault);
     $display("PFB overflow=%b overlap=%b backend=%b frame=%0d PCM frame=%0d channel=%0d IQ frame=%0d",
       dut.receiver_inst.receiver_inst.core_inst.core_inst.overflow,dut.receiver_inst.receiver_inst.core_inst.core_inst.overlap,
       dut.receiver_inst.receiver_inst.core_inst.core_inst.backend_error,dut.receiver_inst.receiver_inst.core_inst.sample_frame,
       dut.receiver_inst.receiver_inst.pcm_frame,dut.receiver_inst.receiver_inst.pcm_channel,dut.receiver_inst.receiver_inst.digital_frame);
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
   if(dut.receiver_inst.receiver_inst.pcm_valid&&dut.receiver_inst.receiver_inst.pcm_ready) begin
     $fdisplay(monitor_fd,"1 %0d %0d %0d 0 0",dut.receiver_inst.receiver_inst.pcm_channel,dut.receiver_inst.receiver_inst.pcm_frame,$signed(dut.receiver_inst.receiver_inst.pcm_data));
     pcm_count=pcm_count+1;
   end
   if(dut.receiver_inst.receiver_inst.digital_valid&&dut.receiver_inst.receiver_inst.digital_ready) begin
     $fdisplay(monitor_fd,"2 %0d %0d %0d %0d 0",dut.receiver_inst.receiver_inst.digital_channel,dut.receiver_inst.receiver_inst.digital_frame,$signed(dut.receiver_inst.receiver_inst.digital_i),$signed(dut.receiver_inst.receiver_inst.digital_q));
     digital_count=digital_count+1;
   end
   if(dut.receiver_inst.receiver_inst.metric_valid||dut.receiver_inst.receiver_inst.event_start||dut.receiver_inst.receiver_inst.event_end||dut.receiver_inst.receiver_inst.gap_detected) begin
     $fdisplay(monitor_fd,"3 %0d %0d %0d %0d %0d",dut.receiver_inst.receiver_inst.metric_channel,dut.receiver_inst.receiver_inst.metric_frame,
       dut.receiver_inst.receiver_inst.metric_valid?dut.receiver_inst.receiver_inst.block_power_sum:58'd0,
       dut.receiver_inst.receiver_inst.metric_valid?dut.receiver_inst.receiver_inst.noise_power_sum:58'd0,
       {dut.receiver_inst.receiver_inst.metric_valid,dut.receiver_inst.receiver_inst.gap_detected,dut.receiver_inst.receiver_inst.event_end,dut.receiver_inst.receiver_inst.event_start,dut.receiver_inst.receiver_inst.rx_active});
     metric_count=metric_count+1;
   end
 end
 integer k,rf,word,digital_total,epoch;
 reg [9:0] route_words[0:CAPACITY-1];
 task run_epoch(input integer which_epoch);
 begin
   rf=$fopen($sformatf("e2e_routes_%0d.txt",which_epoch),"r");
   if(!rf) $fatal(1,"route input file");
   digital_total=0;
   for(k=0;k<CAPACITY;k=k+1) begin
     rc=$fscanf(rf,"%d",word);
     if(rc!=1||word<0||word>1023) $fatal(1,"route input word");
     route_words[k]=word[9:0];digital_total=digital_total+int'(word[9]);
   end
   $fclose(rf);
   write_reg(5'h18,(32'h10000000|CAPACITY),15,0,0);
   write_reg(5'h14,1,15,2,0); // No start with an open route transaction.
   for(k=0;k<CAPACITY;k=k+1) write_reg(5'h18,32'h20000000|{22'b0,route_words[k]},15,0,0);
   write_reg(5'h18,32'h30000000,15,0,1);
   read_reg(5'h18,(32'h00010000|CAPACITY)|(digital_total<<8),0);
   for(k=0;k<CAPACITY;k=k+1) begin
     write_reg(5'h18,32'h40000000|k,15,0,0);
     read_reg(5'h1c,32'h400|{22'b0,route_words[k]},0);
   end
   write_reg(5'h14,1,15,0,0);
   read_reg(5'h10,which_epoch+1,0);
   read_reg(5'h0c,1,0);
   write_reg(5'h18,32'h10000001,15,2,0); // No live mutation.
   read_reg(5'h18,(32'h00010000|CAPACITY)|(digital_total<<8),0);
   wait(adc_armed);
   fi=$fopen($sformatf("e2e_iq_%0d.txt",which_epoch),"r");
   fd=$fopen($sformatf("e2e_pages_%0d.bin",which_epoch),"wb");
   monitor_fd=$fopen($sformatf("e2e_monitor_%0d.txt",which_epoch),"w");
   if(!fi||!fd||!monitor_fd) $fatal(1,"capture files");
   @(negedge clk);
   sent=0;adc_ticks=0;cycles=0;words=0;pages=0;
   pcm_count=0;digital_count=0;metric_count=0;stalled=0;capturing=1;
   while(sent<SAMPLES) begin
     @(negedge adc_clk);adc_valid=0;
     if(adc_ticks%2==0) begin
       rc=$fscanf(fi,"%d %d",ii,qq);
       if(rc!=2||adc_full) $fatal(1,"ADC input");
       adc_iq={qq[15:0],ii[15:0]};adc_valid=1;sent=sent+1;
     end
     adc_ticks=adc_ticks+1;
   end
   @(negedge adc_clk);adc_valid=0;
   repeat(12000) @(negedge clk);
   if(fault||adc_overflow||digital_count!=FRAMES*digital_total||
      pcm_count!=(CAPACITY-digital_total)*((FRAMES*8+24)/25)||
      metric_count!=CAPACITY*(FRAMES/500)||(REQUIRE_PAGES&&pages<1))
     $fatal(1,"Standard totals epoch=%0d PCM=%0d IQ=%0d metrics=%0d pages=%0d",which_epoch,pcm_count,digital_count,metric_count,pages);
   capturing=0;$fclose(fi);$fclose(fd);$fclose(monitor_fd);
   write_reg(5'h14,0,15,0,0);
   repeat(20) @(negedge adc_clk);
   read_reg(5'h0c,2,0);
   read_reg(5'h18,(32'h00010000|CAPACITY)|(digital_total<<8),0);
 end endtask
 initial begin
   repeat(5) @(negedge clk);rst=0;
   repeat(20) @(negedge adc_clk);
   read_reg(5'h0c,2,0);
   write_reg(5'h14,1,15,2,0);
   write_reg(5'h18,(32'h10000000|(CAPACITY+1)),15,0,0);
   read_reg(5'h18,32'h00040000,0); // capacity+1 rejected, no active map or staging transaction.
   write_reg(5'h14,1,15,2,0);
   for(epoch=0;epoch<3;epoch=epoch+1) run_epoch(epoch);
   $display("PASS three Standard runtime-route epochs with %0d slots",CAPACITY);$finish;
 end
 initial begin #60000000; $fatal(1,"Standard epoch E2E timeout");end
endmodule
