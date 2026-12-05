# Stage 2: simultaneous hybrid reference

The selected Kaiser prototype is now used by HybridBank. Input is continuous
complex IQ at 12.8 MS/s, physical frequencies in integer Hz, LO 159.025 MHz.
Output columns correspond to the unique configured frequencies in input order,
50 kS/s each, timestamps at FIR centers in input-sample units. No scan.
A supplied discontinuous start_index is rejected before changing state; call
reset(new_index) after recording a gap. Output cannot span an input gap.

Primary frequencies use the 512-bin bank. A single intermediate half-grid
frequency uses a direct decimated DDC oracle. With two or more intermediate
frequencies, auto selects a single 1024-bin PFB, eight taps per phase, hop 256, with
identical 8192-tap prototype and 50 kS/s output. Non-grid frequencies use direct DDC.
Explicit ddc/dual/dense modes enable equivalence tests. Dual retains the
previous shifted-bank reference; it is not the default dense route.
The dense choice avoids 242 separate full-length DDC filters for the full grid.
It is an algorithmic reference, not a proof of hardware feasibility. Every
configured frequency is computed on every frame; no scanning or activity gating.

The engineering grid has 243 primary and 242 intermediate frequencies; the dense bank maps all 485 directly.
The full-grid test injects every physical center separately while all 485
routes remain active. It checks frequency mapping and gain, not the ability
to separate 485 simultaneously modulated transmissions. The wide prototype
does not isolate overlapping 12.5 kHz channels; subsequent service-specific
filters and realistic near/far experiments are mandatory.

Run: python -m unittest discover -s fpga/reference -v
