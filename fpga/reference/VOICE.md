# Stage 5: continuous NFM audio and independent event gates

AudioResampler: rational 8/25, 50 kHz to 16 kHz, causal 513-tap
Kaiser FIR at 400 kHz, 32 input-sample delay. Comparison against
scipy.signal.upfirdn on 10003 random samples: max error 1.33e-15,
exact equality across 113 chunks. Sampled worst loss 0–3 kHz 0.00072
dB, rejection from 8 kHz 81.36 dB.

VoiceChannel: per-channel filter, FM, resampler, PCM, 10 ms power
blocks, 30 ms attack, 500 ms hang, 1 second pre-roll by default.
Every block is demodulated continuously, including while squelch is
closed. Previous audio is emitted once at event start; no missing
attack blocks. Tail audio is included. Sample indices are local to
the continuous channel epoch, not UTC. FM and filter latency are
reported separately. Adjacent events may intentionally share pre-roll.

Noise estimate adapts only while confidently closed and freezes on
candidate/active signals. Initial noise floor is explicit calibration,
not assumed to be accurate on real hardware. A raised background
may cause a false opening; no automatic adaptation during an open
event that would swallow a long transmission. Thresholds require
recorded-RF evaluation. This is a power gate, not voice recognition,
and not suitable for AIS/DSC. Power dBFS refers to unit complex
amplitude, not calibrated dBm. No packet transport, persistent
storage, end-of-stream/gap event finalizer or real-time claims yet.
For a gap, reject the discontinuity, record loss and reconstruct
the channel pipeline in a new epoch.
