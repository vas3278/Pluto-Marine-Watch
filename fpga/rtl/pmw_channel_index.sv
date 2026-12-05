// Map selected FFT positions to dense channel IDs in ascending bin order.
// Unselected positions are rejected. Mapping is constant for a compiled profile.
module pmw_channel_index #(
 parameter integer N=512,W=$clog2(N),IDW=7,
 parameter [N-1:0] MASK={N{1'b0}}
)(
 input wire [W-1:0] fft_bin,
 output wire selected,
 output wire [IDW-1:0] channel_id
);
 function automatic [IDW-1:0] rank_of(input integer bin_idx);
 integer scan_idx;
 begin
 rank_of=0;
 for(scan_idx=0;scan_idx<N;scan_idx=scan_idx+1)
 if(scan_idx<bin_idx&&MASK[scan_idx]) rank_of=rank_of+1'b1;
 end
 endfunction
 wire [N*IDW-1:0] rank_table;
 genvar table_idx;
 generate for(table_idx=0;table_idx<N;table_idx=table_idx+1) begin: rank_entry
 assign rank_table[table_idx*IDW+:IDW]=rank_of(table_idx);
 end endgenerate
 assign selected=MASK[fft_bin];
 assign channel_id=rank_table[fft_bin*IDW+:IDW];
endmodule
