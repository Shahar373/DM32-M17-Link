<!-- SPDX-License-Identifier: MIT -->
# Voice between the DM32 and the Raspberry Pi over the programming cable (feasibility)

**Question.** Can Codec 2 voice frames travel both ways between the DM32 and the vehicle Pi over the existing cable:
received M17 voice from the radio to the Pi, and Pi voice (for example a Telegram voice message) out through the
radio?

**Labels.** SOURCE REVIEW and calculation. Nothing here was measured on a DM32. Every number marked "estimate" is one.

## Verdict

| Part | Verdict |
|---|---|
| Protocol | **Exists in both directions.** RX streams go to the host on KISS port 2. Host streams go out through port 2 with operator arming. No new opcode is needed |
| Bandwidth | **Ample.** A 3200 stream uses about 6 % of the 115200 Bd line, 12 % in the worst escaping case |
| Firmware memory | **No new buffers** for the transport |
| TX length | **Segmentation needed.** A host stream is capped at 10.5 s (`max_tx` 10 s), and arming lapses. Voice messages, yes; a live intercom, no |
| Electrical | **Main risk, unresolved.** The host's data line is also the PTT line. On another radio with the same jack, traffic in both directions at once latched the line until a power cycle. Untested on the DM32 |
| Session vs. polling | **Conflict to resolve.** Received streams reach the host only while it keeps the session open by sending. The hardware profile says the host must not poll during calls |

**Recommendation.** Feasible for **half-duplex voice messages** with host-side discipline (below), after the
electrical hardware checks. Not for simultaneous two-way audio. Do not run voice over the cable in the vehicle until
checks H1–H3 pass.

## 1. The link

| Item | Value | Source |
|---|---|---|
| Physical | UART0, 115200 8N1, through the CH340 programming cable (K-type jack). No USB data on the DM32 | `docs/hardware/HARDWARE_PROFILE.md` |
| Flow control | None in hardware (DTR and RTS are held low because they can key the radio) | same; `KISS_INTERFACE.md` §3 rule 8 |
| Line capacity | 11,520 B/s each way | 10 bits per byte |
| Codec over KISS | Codec 2 3200 (`VOICE_3200`). `VOICE_1600` is never advertised; 1600 voice+data streams from other M17Link radios are forwarded as raw frames | `m17link_rf.c` `capabilities()` |

## 2. Framing overhead

| Frame | Bytes on the line | Per second |
|---|---|---|
| Stream frame (LICH 5 + cnt 1 + FN 2 + payload 16 + CRC 2 = 26, plus FEND, type, FEND) | 29 typical; 55 worst case (every byte escaped) | 25 frames: **725 B/s** typical, 1,375 B/s worst |
| LSF at the start of a stream | 33 | once |
| RX_META (gateway builds) | about 16 | two per stream |
| GET_STATUS answer (v3) | about 60 | per poll |

Escaping is rare with real payloads: 2 of 256 byte values need it. Line use: **6.3 %** typical, 11.9 % worst.

## 3. Latency (estimate, not measured)

| Path | Contributions | Estimate |
|---|---|---|
| Pi → air | Codec 2 frame (40 ms) + Pi scheduling + CH340 USB latency (up to about 16 ms) + UART (2.5 ms) + frames queued ahead in the radio (host lead, 2–4 frames: 80–160 ms) + preamble and LSF (80 ms) | **200–350 ms** |
| Air → Pi | one frame decoded (40 ms) + host task drain (20 ms poll) + UART (2.5 ms) + USB + the Pi's jitter buffer (80–120 ms) | **150–250 ms** |

Both are fine for voice messages and acceptable for push-to-talk. They are not suitable for full-duplex conversation.

## 4. Flow control and buffering

| Mechanism | Value | Effect |
|---|---|---|
| Host pacing | one frame per 40 ms | the host is the clock |
| Radio's host-stream ring | 8 frames (320 ms) | `queued` and `capacity` in status ext bytes 14 and 15 |
| TNC underrun watchdog | 80 ms without a host frame ends the stream | Pi or USB stalls above about 80 ms cut a transmission. Keep a 2–3 frame lead |
| RX ring to the host | 2,048 B (about 60 frames) | absorbs host-task delays; drops are counted (`ring_drops`) |
| Trust filter (RX) | frames with LICH failure or more than 18 Viterbi corrections are not forwarded | the host sees gaps through the frame numbers |

## 5. The electrical constraint (main risk)

Sources: RadioFoundry `docs/spec/hardware-dm32.md` §6.2 (measured on a DM32), `docs/spec/gotchas.md` 16.2 and 16.5,
and `drivers/input/sharedptt`.

1. **Host data pulls the PTT pin low.** The DM32's PTT pin is the line that carries the host's serial data. The
   shared-PTT gate counts a low pin as PTT only after 50 ms without a good byte and 20 ms held. Continuous host
   streaming keeps the gate closed. This was measured to work on the DM32 against debug link polling.
2. **Both directions at once can latch the line.** On a radio with the same jack wiring, the radio starting to send
   while the host was still sending clamped the line low. Only a power cycle cleared it, and a latched line reads as
   a held PTT.
   - RadioFoundry protects that board with `HRC_HOST_TX_IDLE_MS=2`: the radio waits for the host to stop before it
     sends.
   - **The DM32 board does not set it**, and the DM32 has not been tested for the latch.
   - RadioFoundry lists KISS hosts as a pattern it does not check.
   - Two-way voice is that pattern: the radio forwards a stream frame every 40 ms while the host sends polls or its
     own frames.
3. **The radio's own RF on the cable** pressed PTT on another radio (coiled cable near the antenna). The gate now
   ignores new presses while the radio transmits. Keep the cable away from the antenna; use a ferrite.

**What this means.** Strictly alternate directions: the host sends nothing while the radio may be sending, and the
other way round.

## 6. The session rule and polling

- Received streams go to the host only while a session is open, which is 30 s after the host's last valid KISS
  frame.
- The gateway contract plans GET_STATUS every 0.25 s to hold it open (F4, now documented).
- The hardware profile says the host must not poll during calls (§5, item 2).

**Proposed resolution** (firmware, small; not implemented, needs approval):

- **R2:** while the radio forwards a received stream, the session cannot expire. The 30 s count restarts at the
  stream's end. The host then stops polling at `rx_active` or the first port 2 frame, and resumes about 100 ms after
  the loss frame.
- Estimated cost: tens of bytes of flash, 0 RAM.

## 7. Firmware memory

No new memory is needed for the transport. Everything exists:

| Buffer | Size |
|---|---|
| Port RX ring | 2,048 B |
| Output staging | 1,800 B |
| TNC | 1,288 B |
| Host-stream ring in `radio_m17` | 8 frames |

**Audio on the radio.**
- During host TX, the radio's microphone is not used.
- During RX, the radio plays the call itself and forwards the frames to the host, as it does now.

R2 adds about 20–40 B of flash.

## 8. Pi side (owned by the gateway session)

| Step | Notes |
|---|---|
| Codec | Codec 2 3200 (`tools/scripts/build_codec2.sh`) |
| Telegram audio | Telegram OGG/Opus ↔ 8 kHz PCM (ffmpeg) |
| Receive | Jitter buffer, 80–120 ms |
| Transmit | Segmentation to ≤ 10 s with SENT confirmation per segment (the gateway's plan, contract §4.5) |
| Pacing | Stream pacing with a 2–3 frame lead |
| Half-duplex | Discipline from §5 |

## 9. Hardware changes

| Change | Needed? | Why |
|---|---|---|
| Radio modification | **No** | — |
| A TX/RX/GND-only USB-serial adapter (no DTR/RTS wired) | **Recommended** | Removes the DTR/RTS keying path entirely |
| Galvanic isolation (isolated USB adapter) | **Recommended in a vehicle** | Shared 12 V ground, ground loops |
| Ferrite, cable routed away from the antenna | **Recommended** | RF pickup can read as PTT (§5.3) |

## 10. Hardware checks before any voice use (operator, dummy load)

| # | Check | Pass |
|---|---|---|
| H1 | Debug link / KISS request-answer for 10 min | no PTT, no latch |
| H2 | Radio forwards a received M17 stream while the host is silent | all frames arrive, no PTT |
| H3 | Same, with the host polling every 0.25 s (the contract's plan) | Latch or PTT means the plan is unsafe: stop, power cycle, record. Do not repeat more than needed: a latch draws current |
| H4 | Host 3200 stream, 8 s, through the radio to a second radio | complete, SENT, no underrun |
| H5 | Latency, Pi → second radio's speaker and back, with an SDR timestamp | record |
| H6 | `dropped_host_frames`, `ring_drops`, `zero_fill` after H2–H4 | 0 |
