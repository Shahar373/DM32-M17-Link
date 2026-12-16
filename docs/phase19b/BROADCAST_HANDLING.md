<!-- SPDX-License-Identifier: MIT -->
# Phase 19B.1: broadcast handling and the destination of received messages (IR-19A-2)

Status: implemented (HOST, SIMULATION). The owner's direction: store a received message's destination where it is
available and memory allows, prefer the full identity if it is cheap, never fabricate one.

## Options measured

| Option | RAM (all profiles) | Image | What it records | Decision |
|---|---|---|---|---|
| Full 48-bit destination per message | +6 B x 20 = 120 B, plus padding: 160 B | +6 B a message, version bump | the exact address | not taken: costs RAM in Lean, and is redundant (below) |
| One flag "was broadcast" | 0 | 1 bit | broadcast or not | part of the chosen design |
| **A one-byte destination class in existing padding, persisted as one flag plus one header bit** | **0** (measured: Lean RAM 164,584 B before and after) | **0 B a message; one header bit; no version bump** | broadcast, this radio, another station, unknown | **chosen** |

Why the full address is redundant: `for_us()` accepts a message only if it is addressed to this radio or to
broadcast, or to anyone while no own callsign is set. So a stored destination can only be this radio, broadcast, or
(no callsign) another station. The class keeps all three without 6 bytes.

## The class (`m17l_dst_t`, `firmware/apps/m17l_msgr.h`)

| Value | Set when | Shown as (To:) |
|---|---|---|
| `M17L_DST_UNKNOWN` | loaded from an image that did not record it | not recorded |
| `M17L_DST_BCAST` | received with the broadcast address | everyone (broadcast) |
| `M17L_DST_ME` | received with this radio's address | this radio |
| `M17L_DST_OTHER` | received with another address (only while no own callsign is set) | another station |
| `M17L_DST_STATION` | loaded from an image that recorded "not broadcast" (the exact address was not kept) | one station (direct) |

`dst` sits in the padding after `why`, so `sizeof(m17l_msg_t)` is unchanged. A build check for this is in the
firmware image size (RAM unchanged in every profile, see [MEMORY_REPORT.md](MEMORY_REPORT.md)).

## Save image and migration

| Writer | Reader | Result |
|---|---|---|
| 19B (sets header bit `M17L_MSGR_IMG_DST` 0x20, flag 0x80 per broadcast) | 19B | BCAST or STATION per message |
| 19A or older (no bit, flag 0x80 never set) | 19B | every received message UNKNOWN, "not recorded" |
| 19B | 19A or older | the bit and the flag are ignored; the image loads as before |

The image version is not changed (v1 for default sizes, v2 otherwise), so older builds read 19B images. The header bit
is set only when every inbox message's class is known; if one is not (an old message kept across a save), no bit is
written and all load as "not recorded" rather than guessing (`test_unknown_destination_and_migration`). The firmware itself never
persists this image (it is a host and simulator format until Phase 18B).

## Reply to a broadcast

Message actions on a received broadcast say **Reply to the sender only**. The reply goes to the sender's address,
never to everyone, so a reply to a net call does not go to the whole channel by accident. Sending to everyone stays
an explicit choice (Write in the Everyone chat).
