# Voice frame-loss metadata for the Gateway (G-3)

**G-3** (PR #44 `INTEGRATION_MATRIX.md`): the Gateway voice record shows `lost=0` although the receiver counted missing frames.
Question for the SDR side: can the receiver's loss information be propagated reliably? Answer after a study with ground truth
(SYNTHETIC IQ, HOST): **yes for gaps inside a call and at the head, with a stated limit for the tail, after one SDR bug was fixed.**

## What the receiver knows

`VoiceStream.stats()` (event `voice` → `stats`) per call: `frames_ok`, `frames_untrusted`, `frames_missing` (interior gaps of the
frame-number span), `frames_lead_missing` (a call starts at frame number 0; frames before the first one heard), `tail_unknown`
(no end-of-stream frame arrived, so frames lost at the end cannot be counted), `frames_lost_min` (interior + lead, a lower bound),
`frames_implausible`, `eos_seen`, `end_reason`. `modem.voice_loss_evidence(ev)` returns the dict for the Gateway's
`evidence.engine.stats` (`lost`, `lost_exact`, `tail_unknown`, ...). It is a separate function because `RxFrame` has no loss field
and unknown keyword arguments would break it.

## The bug the study found (fixed here)

An untrusted frame (doubtful LICH, so possibly a corrupted frame number) could stretch the frame-number span: with one 40 ms dropout
one of three seeds gave **`frames_missing` = 6940**, and tail dropouts gave 167 and 8061. Any loss number built on that would have
been noise. The span now moves only on plausible numbers (trusted: ≤ 125 slots ahead, untrusted: ≤ 16, never starts on an untrusted
frame; `frames_implausible` counts the rest). Regression: `test_no_corrupted_frame_number_can_inflate_the_loss_count` (fails on the old code).

## Accuracy (truth from the generator, 75-frame call, CNR 30 dB, 3 seeds)

| Impairment | Truth | Reported |
|---|---|---|
| none | 0 | `lost` 0, exact |
| 40 ms gap | 1 to 2 frames (frame boundary) | 2 |
| 120 ms gap | 3 to 4 | 3 to 4 |
| 400 ms gap | 10 to 11 | 10 |
| head dropout 0.30 s / 0.50 s | 5 / 10 + the frames until late entry | `lost_lead` 13 / 18 (frames never heard, including the late-entry delay) |
| tail dropout (EOS lost) | 5 / 15 | `tail_unknown`, `lost` 0, `lost_exact` false |

Limits stated, not hidden: the tail is **unknowable** without the EOS frame; a late-entry join counts the frames before the join as
lead loss (audio really missing); an `ok` voice frame is **not integrity-checked** (no per-frame CRC): in a 40-call Rayleigh study at
fd 5 Hz, CNR 25 dB one frame in 1995 `ok` frames carried 5 wrong bits (0 of ~8000 at fd 20 and 60 Hz). Messages are different: they
have a CRC-16 and no wrong message was accepted in any study.

## What the Gateway must do (not changed here)

> **Round 6 (Gateway `32a04ce`):** the Gateway now carries the stats: `RxFrame.voice_rx`, `evidence.receiver` (all fields) and
> `evidence.engine.stats.lost = frames_missing + engine_lost`. Head loss and `tail_unknown` are in `evidence.receiver` but not in `lost` or in
> the `rx` summary. See [ROUND6_RECEIVER_AND_GATEWAY.md](ROUND6_RECEIVER_AND_GATEWAY.md) §2. The text below describes `9d3864a`.

At `9d3864a` `radio/modem.py::_voice_done` stores `s.stats()` in `voice_stats` but builds `RxFrame("voice", ...)` without it, so
`core/voice.py` records `lost=0`. The SDR side can now supply `modem.voice_loss_evidence(event)` (or the same dict from
`VoiceStream.stats()`); mapping it into `evidence.engine.stats.lost` is Gateway-owned. PR #44's xfail test
`test_lost_frames_are_visible_in_the_gateway_voice_record` is the acceptance test. On the DM32 path the equivalent is partial
(0-byte loss frame, FN gaps, quality), see [BACKEND_INTEROPERABILITY_MATRIX.md](BACKEND_INTEROPERABILITY_MATRIX.md) row 9.
