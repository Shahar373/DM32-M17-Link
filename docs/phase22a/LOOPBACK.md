# Local audio loopback (Phase 22A.3)

Evidence: **HOST**. The loopback never involves a radio; it says nothing about RF, the radio's microphone, speaker or
timing.

## Mode A: record, then play

Compare tab → tick the consent box → ● Record → ■ Stop. The browser captures at its native rate (echo cancellation,
noise suppression and AGC switched off so the codec hears the raw microphone), uploads the WAV to the local server,
and the lab processes it through 3200 and 1600. Nothing plays while recording, so there is no feedback path. The
recording lives in memory unless "keep a copy" is ticked (then `tools/audio-lab/recordings/`, git-ignored).

## Mode B: live monitoring (optional)

Live loopback tab. Start is disabled until **both** "I am wearing headphones" and "use my microphone now" are ticked.

```
mic ─► AudioContext at 8 kHz (browser resamples) ─► AudioWorklet, 1280-sample blocks (160 ms)
    ─► POST /api/monitor/<id>/chunk (int16) ─► persistent encoder+decoder session (3200 or 1600)
    ─► decoded int16 ─► scheduled playback (gain, default 30 %) ─► headphones
```

Feedback protection:
1. headphone confirmation required; 2. browser echo cancellation on for this mode; 3. output volume starts at 30 %
(squared taper); 4. **howl guard**: input RMS above −12 dBFS for 1.5 s stops monitoring and explains why; 5. at most
4 chunks in flight and 2 monitors per server; idle monitors are closed after 30 s; leaving the tab stops monitoring.

Streaming correctness (test `test_live_monitor_stream_matches_batch`): chunks that do not align with codec frames
give exactly the same samples as offline processing for the fixed-point backend (reference: same loudness contour; its
noise generator is process-global, see AUDIO_ARCHITECTURE §4).

## Measured latency (HOST, this container, headless Chromium with its synthetic fake microphone)

| Component | ms |
|---|---|
| Capture block | 160.0 |
| HTTP round trip incl. codec (median) | 7.2 |
| Codec CPU per block | 0.6 |
| Codec algorithmic delay (reference 3200) | 20.0 |
| Playout buffer | 80.0 |
| **Estimated mouth-to-ear** | **≈ 267** |

The browser's own input/output buffering (typically 10–40 ms each) is not visible to the page and is not included.
The block size favours robustness over latency; it is a lab tool, not a radio model. The radio's own path (20 ms
blocks, 40 ms M17 frames, modem, RF, the other radio's decoder) has different and unmeasured end-to-end latency.

## Future on-radio local diagnostic mode (design proposal only)

Goal: let the owner hear their own voice through the radio's codec **without transmitting**, to judge microphone level
and codec quality on the real hardware.

| Aspect | Proposal |
|---|---|
| Entry | Menu → Tools → "Codec self-listen"; never from a PTT combination |
| TX isolation | The mode never calls the TX path: it takes PCM from the mic task, runs `c2fx_encode`/`c2x1600_encode_half` then the decoder on the local buffer, and writes the speaker buffer. A guard asserts `tx_inhibit` for the whole mode and the PTT key is ignored (screen says "no transmission"). |
| Flow | Record-then-play (preferred: no acoustic feedback): hold a key to record ≤ 5 s into the existing static codec buffers' frame queue, release to play back. Optional live mode only with a headset detected (if the hardware reports it) |
| Memory | Reuse `radio_m17_static_codec_t` (no new RAM); a 5 s 1600 clip is 1,000 B of codec frames, 3200 is 2,000 B |
| Diagnostics | Show peak/clipping of the mic input, codec time per half (existing `c1600_dec_us` counters) |
| Exit | Any other menu action, timeout 60 s, or RX activity (RX has priority) |
| Validation | Simulator first (uiSim), then the hardware checklist in HARDWARE_VALIDATION_PLAN.md |
| Not included | Any RF, any change to modem, framing or TX guards |

This is a request for a future firmware session; see [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) (IR-22A-2).
