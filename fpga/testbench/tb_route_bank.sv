module tb_route_bank;
 reg clk=0;always #5 clk=~clk;
 reg reset_all=1,receiver_stopped=1,stage_begin=0,stage_write=0,stage_commit=0;
 reg [8:0] stage_bin=0;
 reg stage_digital=0;
 reg [7:0] stage_count=0;
 wire active_valid,stage_busy,stage_error;
 wire [7:0] active_count,active_digital_count;
 reg [6:0] lookup_id=0,readback_id=0;
 wire [8:0] lookup_bin,readback_bin;
 wire lookup_digital,lookup_valid,readback_digital,readback_valid;
 pmw_route_bank dut(.*);
 task begin_plan(input integer route_total);
 begin @(negedge clk);stage_count=route_total;stage_begin=1;@(negedge clk);stage_begin=0;end
 endtask
 task put_route(input integer fft_position,input reg digital_kind);
 begin @(negedge clk);stage_bin=fft_position;stage_digital=digital_kind;stage_write=1;@(negedge clk);stage_write=0;end
 endtask
 task commit_plan;
 begin @(negedge clk);stage_commit=1;@(negedge clk);stage_commit=0;end
 endtask
 integer route_idx;
 initial begin
   repeat(3) @(negedge clk);reset_all=0;
   if(active_valid) $fatal(1,"unexpected default active");
   begin_plan(96);
   for(route_idx=0;route_idx<96;route_idx=route_idx+1) put_route(route_idx*5,route_idx%2);
   commit_plan;
   if(stage_error||!active_valid||active_count!=96||active_digital_count!=48) $fatal(1,"mixed plan");
   for(route_idx=0;route_idx<96;route_idx=route_idx+1) begin
     lookup_id=route_idx;readback_id=95-route_idx;#1;
     if(!lookup_valid||lookup_bin!=route_idx*5||lookup_digital!=(route_idx%2)||
        !readback_valid||readback_bin!=(95-route_idx)*5) $fatal(1,"route readback");
   end
   begin_plan(2);put_route(10,0);put_route(10,1);commit_plan;
   if(!stage_error||active_count!=96) $fatal(1,"duplicate accepted");
   begin_plan(2);put_route(11,0);commit_plan;
   if(!stage_error||active_count!=96) $fatal(1,"partial accepted");
   begin_plan(97);
   if(!stage_error||stage_busy) $fatal(1,"capacity");
   receiver_stopped=0;begin_plan(1);put_route(9,1);commit_plan;
   if(!stage_error||active_count!=96) $fatal(1,"live mutation");
   receiver_stopped=1;begin_plan(96);
   for(route_idx=0;route_idx<96;route_idx=route_idx+1) put_route(route_idx,1);
   commit_plan;
   if(stage_error||active_digital_count!=96) $fatal(1,"all digital");
   begin_plan(96);
   for(route_idx=0;route_idx<96;route_idx=route_idx+1) put_route(route_idx+100,0);
   commit_plan;
   if(stage_error||active_digital_count!=0) $fatal(1,"all voice");
   begin_plan(1);put_route(511,1);commit_plan;
   lookup_id=0;readback_id=1;#1;
   if(stage_error||active_count!=1||lookup_bin!=511||!lookup_digital||readback_valid) $fatal(1,"single route");
   $display("PASS programmable route banks: 96 mixed/all voice/all digital, single, duplicate/partial/live rejection");
   $finish;
 end
 initial begin #100000;$fatal(1,"route bank timeout");end
endmodule
