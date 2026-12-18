# DM32 serial line: gateway-side discipline and session retention

**Status:** implemented in `vgw/m17link_vgw/radio/dm32/line.py`. Tested in SIMULATION only
(`tests/unit/test_dm32_line.py`, against the SDK's virtual radio). Nothing here is verified on a DM32.

## Why

The firmware session's review (PR #26, `docs/post-rc1/VOICE_OVER_CABLE.md`) found:

- On the programming cable, the host data line is also the radio's PTT line.
- On another radio with the same jack, traffic in both directions at once latched that line until a power cycle.
  A latched line reads as a held PTT. This is not tested on the DM32 (hardware check H3).
- The radio forwards a received M17 stream (one frame every 40 ms) only while the host session is open. The session
  lapses 30 s after the host's last valid KISS frame.

The gateway contract's first plan was to poll GET_STATUS every 0.25 s and so keep the session open during a call.
That puts traffic in both directions at once. **It is not assumed safe.** The gateway does not do it.

## Rules

| # | Rule | Default |
|---|---|---|
| 1 | Bytes from the radio that arrive outside the answer window of our last request are the radio speaking on its own (a forwarded stream, an inbound message). From then on, **the gateway writes nothing** until the line has been silent for `quiet_resume_s` + `guard_s`. This covers status polls, outgoing messages and the "Host TX?" arm request. | answer window 0.15 s, quiet 0.3 s, guard 0.1 s |
| 2 | Idle: poll slowly, at most every `session/3`, so the session never lapses while idle. | 5 s |
| 2b | A transmission is waiting for a fresh channel report (G1): poll faster for 3 s. | 0.5 s |
| 3 | The radio reports an M17 call (`rx_active`, firmware F1) but does not forward it: poll slowly. | 2 s |

While rule 1 holds, `process()` (where the SDK writes) is not called. The SDK's reader thread keeps reading. The
`LineWatch` transport proxy records every write and read. Its counter `writes_while_radio_sending` is the evidence
that the rule held. It is shown under `health.line.wire` and is expected to stay 0.

A message submitted while the radio sends waits as `QUEUED`. The channel report also ages past 2 s, so G1 blocks
the transmission anyway. Once the line is quiet, the gateway polls, gets a fresh report and transmits.

## Without session retention (today)

If a forwarded call lasts longer than 30 s, the session lapses while the gateway stays silent. The radio then stops
forwarding. The gateway sees silence and sends one request, which reopens the session. That request cannot overlap
forwarding: the radio forwards only after it has received our complete frame.

The cost is a gap in the forwarded audio at each 30 s boundary. Today this costs nothing, because the DM32 backend
does not take voice from the cable.

## With session retention (firmware proposal R2)

With R2, the radio keeps the session while it forwards a stream and restarts the 30 s count at the stream's end. The
same rules apply unchanged, and the stream is no longer cut.

The firmware has not said how a radio would announce R2. The request is item **F6** in
[FIRMWARE_HANDOFF.md](FIRMWARE_HANDOFF.md). Until a radio announces it:

- `session_retention` stays `false`.
- The health report says gaps are expected.

## What this cannot do

- It cannot prevent a latch that the radio causes on its own.
- It proves nothing about the DM32's electrical behaviour.

Hardware checks H1–H6 from PR #26 remain operator work, with a dummy load. H3 is the 0.25 s polling latch test.
The hardware advice from PR #26 also stands, since this software cannot replace it:

- an adapter that carries TX/RX/GND only;
- isolation;
- a ferrite.

## Update: firmware session hold (PR #29/#36) and the three conflicting numbers (K26)

Firmware handoff: `docs/post-rc1/GATEWAY_VOICE_HANDOFF.md`, `SESSION_HOLD_AND_PTT_LINE.md` (HOST/SIMULATION verified there,
HARDWARE_UNVERIFIED). The gateway rules (`radio/dm32/session.py`, `line.py`), SIMULATION only:

| Number | Source | Gateway behaviour |
|---|---|---|
| 0.25 s status poll | SDK default | not used: idle poll 10 s (config max 20 s; the firmware suggests a keepalive about every 20 s), 0.5 s only while a transmission waits for a fresh channel report, never during a call |
| 3 s stale | Phase 10 adapter `STALE_S` (unchanged) | not used for arming: a status is current for arming for max(15 s, 1.5 x idle interval); the adapter's own `stale` flag is informational |
| 30 s session | radio | keepalive well inside it; **TX rights lapse after 30 s of host silence or a radio restart** and need a *newer* status showing `armed` (the operator's confirmation) |
| Call active | `line.py` rule 1 | no write, no TX; after the line has been quiet (0.4 s) **one** keepalive follows (POST_CALL), inside the radio's 2 s window, then idle polling resumes |
| Capability bit 11 `SESSION_HOLD` | GET_INFO | read; absent = visible warning that a call longer than 30 s loses its tail (the gateway still does not poll during calls) |

Not done: the SDK `pause_status()` API (the gateway only calls `process()` when the line allows writes), declaring the
host role (RX_META is not read yet), and everything hardware (H2b, H7, H8).
