# DSP core v0.0.7 — first streaming reference

Existing offline PFB/DDC preserved. streaming.py adds stateful PFB and DDC with
absolute sample indices (filter-center timestamps), fm.py adds a phase discriminator
and audio FIR, signals.py deterministic NFM and noise. No implicit gap recovery:
callers must reset the instance on discontinuity and maintain external epoch.
Run from repository root:
```
python -m pip install -r fpga/reference/requirements.txt
python -m unittest discover -s fpga/reference -v
python fpga/reference/benchmark.py
```
Benchmark is analytical FIR response, not RF sensitivity or hardware timing.
512+shift means two independent banks at offsets 0 and 12.5 kHz; overlapping
responses do not imply that adjacent modulated channels are separable.
1024 configuration uses 5 kHz cutoff as a comparison candidate, not a selected design.
DDC is deliberately slow direct FIR oracle. FM output is normalized floating point,
at fs/decimation; no deemphasis, 16 kHz resampler or squelch yet.
Next: multitone near/far and modulated adjacent-channel tests, fixed-point,
full-grid streaming benchmark, AIS/DSC, resource synthesis. No real-time or
hardware readiness claims. No changes to firmware or radio transmission.
