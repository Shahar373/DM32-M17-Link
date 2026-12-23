<!-- SPDX-License-Identifier: MIT -->
# DATA ONLY: what exists, what does not, and why FP2 leaves it out

Read from code, overlays and build profiles on `integration/field-preview-2.1` (2026-12-22). No radio was used. "DATA ONLY" is used for three
different things in this repository; most confusion comes from that.

## The three things

| | A. Standard M17 data types | B. APL, this project's transfer layer | C. Voice messages |
|---|---|---|---|
| What | the M17 specification's stream and packet modes | fragments, acknowledgement bitmap, CRC-32 on top of A | coded audio carried as a file by B |
| Who understands it | any M17 radio (frames), see note | only M17Link software | only M17Link software |
| Where | core library, overlays, `m17_tnc.c` | `host/sdk/python/m17link/apl.py`; receiver subset in C, overlay 1670 | `docs/data-only-voice/`, `m17l_vmsg` |
| On the handheld | relays it for a host | receive text only, experimental profiles | **refused by the build** (product decision, RC2) |

Note: a data stream's *contents* have no standard application format, so another M17 radio shows a data call at most.

## A. Standard M17 types

| LSF type | Name | Payload | In this project |
|---|---|---|---|
| stream, data type 2 | voice 3200 | 16 B per 40 ms | live voice, in FP2 and FP2.1 |
| stream, data type 3 | voice 1600 + data | 8 B voice + 8 B data | in FP2; the voice deadline is not proven |
| stream, data type 1 | data stream ("DATA ONLY" in the SDK) | 16 B per 40 ms = 3200 bit/s | **host only**, KISS port 2: `u16 length, data, CRC-16`, up to 3,836 B |
| stream, data type 0 | reserved | – | not used |
| packet | packet mode | 25 B per 40 ms, up to 823 B | SMS, GPS, APL |

The data stream has one CRC over the whole datagram, no sequence identity of its own, no acknowledgement and no repeat: one lost frame loses up to
3,836 B. The radio is a relay: it has no source, no consumer and no screen for it, needs TX arming by the operator, and ends host streams after
10.5 s. The end-to-end audit in `docs/development/DATA_ONLY_AUDIT.md` lists host pacing and zero-fill problems (D-01 to D-03); its fixes are
proven in simulation only.

## B. APL and overlay 1670

`CONFIG_M17LINK_DATAONLY` does **not** switch on the data stream. It links an APL *receiver* that takes APL fragments out of M17 **packets**.

| Limit in firmware | Value |
|---|---|
| Direction | receive and acknowledge; the sender functions are not linked |
| Memory | one 1,024 B message slot in RAM, nothing in flash; a partial lives 120 s |
| Repeats of a finished message | 16 remembered for 120 s |
| Content | text only; other kinds are refused |
| Fragment | at most 100 B (the packet ring holds 128 B per packet) |
| Screen | none reads the result |
| Cost (measured by the overlay's author) | 1,868 B flash, 1,480 B static RAM, stack unchanged; needs `M17LINK_RELIABLE` |
| Profiles | `m17link-preview-reliable-dataonly` and two old RC profiles; in no recommended one |

Host APL (Python) is complete: selective acknowledgement, `DELIVERY_UNKNOWN` as a final state, no automatic repeat of an unknown outcome.

### Why FP2 excludes it

1. The receiver **answers by radio**. Overlay 1670's policy and the FP2 preflight treat that as a transmission the operator has not switched on; the
   build refuses an FP2 image that links it.
2. It is half a feature: no sender, no screen.
3. No part of it has hardware evidence.

## C. Voice messages

`m17l_vmsg` (overlay 0306) was superseded in RC2: **no stored voice on the handheld**, because no flash area is confirmed free and RAM holds seconds,
not minutes. On a computer the path works in SIMULATION (Codec2 or Opus file, APL, packet or stream bearer).

## Persistent storage on the DM32

| Area | Finding | Class |
|---|---|---|
| 16 MB data flash below `0x700000` | write floor: never written by this project | verified in code |
| `0xF00000`–`0xFFFFFF` | the radio's own codeplug | verified in the storage study |
| calibration and boot areas | outside anything a project may touch | verified in the storage study |
| `0xEC0000`–`0xEFFFFF` (256 KB) | listed "for future review", inside the ID database's second area | **unknown**; not free |
| `0x71B000`–`0x71DFFF` (12 KB) | satellite store, only when that feature is off | inferred |

So nothing here assumes storage on the handheld. Source: `research/storage/ownership_map.json`.

## Gaps that matter for HD DATA

| Gap | Consequence | Handled in [HD_DATA_PROTOCOL](HD_DATA_PROTOCOL.md) by |
|---|---|---|
| CRC over a fragment or datagram, not over a frame | one bad 40 ms frame costs a whole fragment | CRC per frame, bitmap per frame |
| "Not seen" cannot be told from "delivered, then restarted" | a safe repeat is impossible | the receiver states how far back its memory reaches |
| No session identity on type-1 streams | fragments of two transfers can mix | session number masked into each CRC |
| The TNC accepts only standard M17 frames | the gateway cannot send a new frame type through a DM32 today | a firmware change, stage 3 of the roadmap |
