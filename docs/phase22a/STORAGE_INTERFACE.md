<!-- SPDX-License-Identifier: MIT -->
# Voice message storage interface (proposal for Phase 18)

**Status: PROPOSAL.** No code in this phase implements it; the storage implementation belongs to the persistent-storage
session (Phase 18) and is read-only here. This file states what voice messages need from that store, so Phase 18 can
decide whether and how to serve it.

## 1. What voice messages need

| Need | Value |
|---|---|
| Record size | 2,000–24,000 B for 5–60 s at 3200; half that at 1600 ([VOICE_RECORDING_FEASIBILITY.md](VOICE_RECORDING_FEASIBILITY.md)) |
| Write pattern | append-only while recording: 400 B/s (3200) or 200 B/s (1600) |
| Read pattern | sequential, 8 B per 20 ms (3200) or per 40 ms (1600), real time |
| Count | ≤ 8 messages (as the RAM prototype) |
| Deletion | whole message; oldest first when full |
| Integrity | a message must never play back frames from another message or garbage |
| Power loss | keep everything up to the last committed block; never corrupt older messages |

## 2. Proposed record format

All integers little-endian (as the firmware stores); one message = one header + N blocks.

```
Header (32 B)
  0  magic      "VMS1"
  4  id         u32 (never 0)
  8  peer       u8[6]   48-bit M17 address (0 = recorded locally)
 14  codec      u8      0 = 3200, 1 = 1600 (as m17l_vmsg_codec_t)
 15  flags      u8      bit0 local recording, bit1 cut, bit2 unheard
 16  at_s       u32     seconds since boot or RTC epoch if valid
 20  frames     u32     0xFFFFFFFF while open (programmed at close)
 24  reserved   u32     0xFFFFFFFF
 28  crc32      u32     over bytes 0..23 with frames = 0xFFFFFFFF

Block (header 8 B + up to 256 B frames)
  0  seq        u16     block number within the message
  2  len        u16     bytes of frames (multiple of the codec's frame bytes)
  4  crc32      u32     over seq, len and the frames
  8  frames
Commit word after the last block: "VEND" + frames count (programmed last)
```

- A block is written only when full (256 B = 0.64 s at 3200, 1.28 s at 1600) or at the end of the message, so a
  power cut loses at most one block of audio.
- On read, a message ends at the first block whose CRC fails or that is erased; without "VEND" it is marked cut.
- The header CRC excludes `frames`, which is programmed once at close (NOR can only clear bits: 0xFFFFFFFF → value).

## 3. Proposed C interface (names only; for Phase 18 to accept, change or reject)

```c
typedef struct vstore vstore_t;               /* owned by the Phase 18 store */
int  vstore_begin(vstore_t *s, uint64_t peer, uint8_t codec, uint32_t *id_out);   /* evicts oldest if full */
int  vstore_append(vstore_t *s, uint32_t id, const uint8_t *frames, uint16_t len); /* buffers to a block */
int  vstore_end(vstore_t *s, uint32_t id);                                      /* flush + commit word */
int  vstore_read(const vstore_t *s, uint32_t id, uint32_t frame, uint8_t *out, uint16_t n);
int  vstore_list(const vstore_t *s, uint32_t *ids, unsigned max);
int  vstore_delete(vstore_t *s, uint32_t id);
```

`m17l_vmsg` (RAM) keeps its API; a future adapter could move a finished RAM message into `vstore` in the background.

## 4. Constraints carried over from existing storage work

- Erase unit 4 KB (`STORAGE_SECTOR`); writes below 0x700000 are refused by RadioFoundry; **no free range is
  documented** (`docs/architecture/STORAGE.md §1`, `docs/memory/EXTERNAL_FLASH.md §3`). Region choice is Phase 18's.
- Use the existing log-store rules (`m17l_log`): commit word last, never erase the sector holding the newest record,
  wear-level in ring order, refuse foreign data until claimed.
- Writes must not run during RX/TX audio deadlines: record into RAM blocks and program in idle time.
- No write to physical flash before an explicit plan and power-cut test (ROADMAP Phase 18).

## 5. Host model

The lab can produce exact frame streams (`audiolab.codecs.run_codec(...).bits`) of any length for testing a host model
of this store. That model is not written in this phase (it belongs to Phase 18's files); see
[INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) IR-22A-4.
