<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Phase 11.7: could the radio send DATA ONLY by itself?

Status: DESIGN_ONLY (a feasibility study). No code, no transmission.

## Question

Today DATA ONLY (M17 stream type 1) comes only from a computer over M17 KISS. Could the DM32 send a DATA ONLY
stream from its own keypad, with no computer?

## Short answer

Technically yes; not recommended now. The radio has nothing to send that its packet mode does not already send
better. A standalone sender would be a second TX path from the UI, which this phase must not add.

## What the radio could send

| Content on the radio | Size | Better carried by |
|---|---|---|
| A typed message | up to 80 B (VD) or up to the store's limit as M17 SMS | packet (CRC-16, receipt possible) or voice+data |
| A quick reply | up to 24 B | the same |
| Position, battery, status | under 30 B | the station report in the voice+data channel (exists) |
| A file | — | none: the radio has no file store, and this phase writes no flash |

DATA ONLY's strength is long payloads at 2,853 to 3,162 bit/s (`docs/development/THROUGHPUT.md`). A radio-made
payload is at most a few hundred bytes. In that range a packet is as fast or faster. 100 B takes 0.322 s as a
packet. As DATA ONLY it takes 7 frames, about 0.40 s: 0.28 s of frames plus the 0.12 s of preamble, LSF and EOT that
the 25-frame case in that table implies (1.12 s - 25 x 40 ms). Packet mode also has a CRC, which DATA ONLY lacks per
frame.

## What it would take

| Part | Exists | Needed |
|---|---|---|
| Frame queue to the modem | yes: the host stream queue, 8 frames (320 ms) | a UI-side producer that fills it every 40 ms |
| TX permission | yes: PTT, the TX guard, TX inhibit, RX-only checks | the same checks on the new path; no change to them |
| End-to-end check | no (DATA ONLY v1 has none) | a CRC or the APL framing from Studio (Phase 8) on the radio |
| Receive side | Studio decodes DATA ONLY | a radio-side receiver screen, or "computer only" |
| Operator UI | none | a screen to pick content and start, and the transfer status (exists, DATA_ONLY_RADIO_UI.md) |

Memory: a producer needs the payload (at most a few hundred bytes, which could reuse the message store) and a
16-byte frame buffer. Under 100 B of new RAM and 1 to 2 KB of flash, by comparison with the host stream code. Its
timing (one frame each 40 ms from the UI or a timer) is the hard part. The brief rules out RTOS priority changes,
and the UI task cannot promise 40 ms.

## Rules that decide it

- "No automatic transmission features": a standalone sender is operator-started, so it would be allowed, but each
  new TX path is a review item for TX authorization.
- "No modification of TX authorization or TX protections": the sender must use the existing checks unchanged.
  That is possible, but it needs review on hardware.
- "No RTOS priority changes": the 40 ms producer must not need one. The host path avoids it because the host
  supplies frames over the serial link and the queue absorbs jitter.

## Recommendation

Do not build it now. If Shahar wants radio-made data later:
1. Carry it as packets (CRC, receipts), which the radio already sends.
2. If a stream is still wanted, build the producer as a host-stream-queue client with the existing TX checks, and
   test the 40 ms timing on the bench first (BLOCKED_BY_HARDWARE).
