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
