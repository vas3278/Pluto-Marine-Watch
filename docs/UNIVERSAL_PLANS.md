# Universal receiver plans (approved direction, initial compiler)
Maximum 96 physical frequencies, arbitrary mix of voice and digital IQ.
Input: JSON channels list and/or grids with start_hz, step_hz, count,
mode, prefix. No arbitrary code evaluation. Multiple grids and exceptions
via explicit lists; duplicates rejected. Frequency and mode never silently
rounded or replaced. Initial compiler accepts sparse or regular subsets
of a common 25 kHz raster with arbitrary raster origin; off-raster
requests explicitly rejected pending fractional DDC/finer-grid design.
Choose LO within usable band and RF tuning bounds. Marine default is
the existing candidate list with 87 voice and six digital routes.
Mixed regional voice/data allocations default to NFM as before; no
automatic protocol detection. AIS/DSC/ASM/AMRD labels are not decoder claims.
Stock AD9363 325 MHz–3.8 GHz; experimental extended tuning explicit,
marine requires it. Edge guard provisional (35.5 kHz), not calibrated.

Example:
```sh
python -m pmw.plan_builder config/marine_channels_candidate.json --allow-extended-tuning --output marine-plan.json
```

All routes shall get shared 10 ms power/noise/activity and gap metrics
before modulation-specific processing. Digital IQ continues regardless
of squelch. Stable dense IDs within a plan, plan hash, separate epoch
on activation. No live retune while acquiring. Planner reports expected
bandwidth and cycle budgets, never certifies unmeasured hardware.
For 96 digital routes the calculated stream is 31.5072 MB/s before
page framing, versus 4.1472 MB/s for 96 voice routes.
These extremes are structurally expressible, not yet hardware approved.

Next: unify route classifier across existing ARM/RTL generators, implement
all-route metric pipeline, handle zero voice or zero digital routes,
parameterize resource allocation, test 1/96 and mixed extremes,
verify actual memory/throughput and synthesis. Introduce finer raster
or bounded off-grid DDC with independent numerical reference and
resource accounting. Only activate a plan against matching measured
capability manifest and matching bitstream/driver; reject unknown
resource budget. Runtime loading is not implemented by this commit.
