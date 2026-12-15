# SDR decoder audit — Phase 12.3

Status: IMPLEMENTED, HOST_VERIFIED, SIMULATION_VERIFIED. Not HARDWARE_VERIFIED: no physical IQ of the experiment
exists, and nothing below replays one.

## The field counters, explained

The operator's receive session (RSP1A, SDRconnect) decoded the two messages that were sent, "QSL" and "הכול תקין",
and showed: sync 15, packets 6, CRC 2 valid / 4 failed, "1600 frames" 3. The open question was whether the four
failed CRCs were four lost messages. They are not evidence of that.

| Counter (old name) | What it counts | Why it is larger than the number of messages |
|---|---|---|
| sync (`m17_sync`) | every time the demodulator locked on something that looked like an M17 sync word | the sync detector runs on noise too. 60 simulated minutes of Gaussian noise alone gave **237** locks and no message |
| packets (`packet_received`) | packet-mode frames the demodulator assembled, before any CRC | a noise lock that happens to look like a packet frame becomes a packet candidate. The same hour of noise gave **23** |
| CRC fail (`crc_fail`) | packet candidates whose CRC-16 did not check | 6 candidates − 2 good = 4 that did not check out. A real message that failed would also land here, but nothing ties these four to a transmission |
| 1600 frames (`stream_frames`) | stream-mode frames (the 3200/1600 voice+data layout), before any check | noise locks also yield stream candidates: **79** in the noise hour. With no LSF of their own they are not trusted |

What would point at a lost message instead: a valid LSF with no packet after it, or a CRC failure in the middle of a
transmission whose LSF and neighbouring frames are good. The new counters below separate those cases. The field
numbers do not by themselves decide it, and **no physical IQ recording of that session exists**, so it cannot be
replayed. The SYNTHETIC case `experiment_two_msgs_SYNTHETIC` sends the same two texts with stretches of noise between
them. It is inspired by the experiment; it is not that capture and does not reproduce its counters.

## A real defect found: stale sender attribution (fixed)

`Decoder._tx` kept the last valid LSF for as long as the decoder ran. A packet whose own LSF was lost (a fade during
the first 40 ms) was reported under the previous transmission's callsign. Shown in a test on SYNTHETIC IQ: before the
fix, "second" sent by N1TEST was reported as sent by 4X1AB.

Fix (commit bc0e077):

- The C receiver (`m17_rx.c`) already reset its session LSF on each new lock. The Python SDK now passes it on with
  each packet event (`lsf`, `lsf_crc_ok`; `host/sdk/python/m17link/core.py`).
- The decoder attributes a packet only to the LSF of its own event. A packet with no session LSF is dropped and
  counted as `packet_no_session_lsf`. The end of a transmission (EOT, or the lock lost) clears the held LSF and counts
  `lsf_expired`.
- Tests: `tests/sdr/test_sdr_attribution.py` (4 tests; they fail on the old decoder), dataset case
  `lost_lsf_not_attributed` (expects "first" and "third", never "second" under the wrong callsign).

## Candidates and validated, side by side

`Stages.summary()` (and `ReceiverRun.status()["summary"]`, written into each session's `summary.json`):

```
candidates: sync_locks, packets, stream_frames                  (noise can make these)
validated:  lsf, packets_crc_ok, packets_with_session_lsf,
            stream_frames_trusted, stream_frames_1600_voice_data, messages
rejected:   lsf_crc_fail, packet_crc_fail, packet_without_session_lsf, messages, duplicates, reasons
note:       Candidates include noise: a failed CRC is not evidence of a lost message.
```

Studio's SDR monitor shows the same three groups and a one-line session summary
(`docs/development/ui-previews/phase12-4/studio/`).

New counters: `packet_validated`, `packet_no_session_lsf`, `stream_trusted`, `stream_voice_data`, `lsf_expired`,
`nonfinite_samples` (NaN/Inf samples are zeroed and counted, so one bad buffer cannot poison the filters).

## Dataset

`python -m m17link_sdr dataset make DIR` / `dataset check DIR`: 11 SYNTHETIC SigMF cases, all PASS
(`docs/phase12/results_12_4/dataset_check.txt`). Each row now shows sync candidates beside validated messages.

## Recording and replay

Unchanged rules: IQ is never recorded by default; Studio's "Record IQ" is bounded (1–600 s) and writes SigMF.
A file source is labelled REPLAY (SYNTHETIC when the SigMF metadata says so), and the Telegram bridge refuses every
message that is not LIVE unless the API is the offline mock (`bridge.py`: "messages are never sent to a real Telegram
chat"). Studio never forwards at all. Diagnostics export leaves IQ out unless `--include-iq` is given.

## Limits

- Synthetic noise is Gaussian. It does not represent every real interference condition.
- Levels are uncalibrated dBFS; nothing here estimates dBm or SNR.
