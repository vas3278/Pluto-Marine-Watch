# P0.2 long ADC-to-DMA functional regression

544 frames per Standard/Compact profile; all 93 routes, independent ADC
clock and realistic valid cadence, deterministic DMA stalls. Default
8192-byte PMD1 pages are captured from AXI and parsed by the actual
Python readers. Exact digital IQ and block power use independent integer
PFB reference; PCM and metric transport compare with pre-transport RTL
taps. PCM arithmetic has separate golden-vector tests, not an independent
full-chain PCM oracle here. Check PCM cadence, counts and route coverage.
Finite stream has no final drain: report and bound incomplete blocks/pages,
do not silently count the suffix as delivered. No hardware throughput,
CDC timing, RF or PMW1 archive acceptance claim.

The 93-route E2E results above are the historical static baseline, not acceptance of Standard 04. That profile needs separate 36-route dynamic tests (including all-voice, all-digital, mixed and an epoch map change) when RTL simulation is authorized again.


## Dynamic Standard test (full simulation pending)

`run.py` selects `tb_standard_epochs` for N=512 instead of the historical
static 93-route E2E. This test drives the real controlled receiver and
independent ADC clock, stages and reads back all 36 entries through AXI-Lite,
rejects 37 entries and live writes, and changes the map without a global
reset. The first epoch uses the mixed factory plan; the second uses a
different 36-frequency all-IQ plan; the third uses 36 voice routes. Each capture is decoded separately so
page sequence, sample counters, route kinds and dense IDs must restart under
the correct plan. The Python check compares IQ and power with FixedPFB,
compares PCM to its pre-transport tap, and checks the complete PMD1/PMW2
prefix through the production DMA adapter. The all-voice case checks PCM cadence across the full receiver. Physical throughput/timing require Vivado and a board. The local MAC test separately checks bit-exact output with stalls and a 36-voice burst without stalls.

Host-only fixture check (does not execute HDL):
`python -m unittest discover -s fpga/testbench -p test_e2e_standard_contract.py`.
It exercises the runtime plans, PMD1/PMW2 framing, route-kind binding, the
first unavailable ID and Python's 37-entry rejection. Fixture passes are
not evidence of a passing RTL simulation or hardware signoff.

When RTL simulation is authorized, the Standard-only entry point is
`python fpga/testbench/e2e.py --work-dir /path/to/new-directory`. It does not
run Compact. Add `--prepare-only` to generate Standard vectors and headers
without invoking HDL tools. The suite tests the bench datapath, not a live
RF configuration or physical DMA driver.

For a bounded clock-cadence check rather than the long regression, run
`python fpga/testbench/e2e.py --smoke --work-dir /path/to/new-directory`.
It drives 12 ADC frames per plan (mixed, all-IQ, all-voice), checks the
captured IQ against the Python model, and checks PCM cadence. Adding
`--core-mhz 95` changes the simulated core clock only, while the ADC input
cadence remains 12.8 MS/s. This check neither fills a PMD1 page nor measures
physical timing, and does not replace the full regression.
