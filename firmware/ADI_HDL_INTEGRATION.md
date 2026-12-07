# Pinned ADI Pluto integration plan (not yet a validated Vivado design)
HDL revision 1978df2985ce230f3a50b717accd7066609866ec.
Keep stock system_top.v, AD9361 SPI/control, RX HP1 and TX HP2.
Add PMW module reference pmw_pluto_rx with generated profile headers and memory files before system BD construction.
ADC tap: axi_ad9361/l_clk, adc_data_i0 (low 16 bits), adc_data_q0 (high 16 bits), both adc_valid_i0 and adc_valid_q0 qualified together. Tap BEFORE stock decimator; verify signed format and rate in bench. CPU and PMW AXIS clock sys_cpu_clk 100 MHz.
New axi_dmac: source type 1 (AXIS), destination type 0 (memory), source 64-bit, noncyclic, no 2D, no sync transfer start. Candidate HP0, independent from stock channels. Connect s_axis_aclk and destination clock to sys_cpu_clk, appropriate active-low reset. Verify address and IRQ assignments in generated BD, do not enable DT until validated.
Proposed addresses (not assigned): PMW control 0x43c10000, DMA 0x7c450000, PS IRQ index 10. Pinned stock BD already uses 0x41600000, 0x79020000, 0x7c400000, 0x7c420000, 0x7c430000, 0x7c440000; Linux also reserves 0x43c00000..0x43c0ffff for MathWorks. Verify actual map and IRQ mapping in Vivado before generating DT.
Profile ID is now the leading 32 bits of SHA-256 over canonical configuration, coefficient file hashes and ABI v1. Full digest and numeric ID are exported in profile.json; PMW_PROFILE_ID in receiver_profile.vh. This is a compatibility check, not authentication or a collision-proof identity. DT/runtime export and cross-platform reproducibility remain to be verified.
No TX behavior change. No device binding or flashing. Stock + PMW may exceed XC7Z010 resources: synthesis is mandatory before selecting retention of stock RX.

Draft extension: `firmware/pmw_pluto_bd.tcl` (cda86f0). It assumes the module-reference sources are loaded before stock BD creation, and Vivado infers named s_axi/m_axis interfaces. Verify metadata, address segment, reset polarity and interrupt map before DT. The script has not run in Vivado. Next: reproducible pinned source preparation, profile fingerprint and elaboration CI verification; then physical resource/timing checks.
