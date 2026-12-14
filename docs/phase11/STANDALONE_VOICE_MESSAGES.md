<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Phase 11.8: voice messages on the radio, without a computer

Status: the store is IMPLEMENTED and HOST_VERIFIED (unit test, ASan and UBSan). The screen is SIMULATION_VERIFIED
(simulator only, by construction). Recording and playback are DESIGN_ONLY. Airtime on the air is
BLOCKED_BY_HARDWARE. Nothing records, plays or transmits audio.

## Question

Can the DM32 keep a received M17 voice transmission and play it back later ("voicemail"), or record the operator's
voice and send it later, with no computer? What would it cost in memory, airtime and timing?

## Audio APIs on the radio (audit)

From `core/m17/m17Voice.h` (RadioFoundry's M17 voice path, with the DM32-M17-Link 1600 additions):

| API | What it does | Use for voice messages |
|---|---|---|
| `m17VoiceBegin/Poll/End` | the receive stream: decoded voice to the speaker | the live path; playback would run beside it |
| `m17VoiceTxStart/TxKeyed/TxRelease/TxStop` | PTT: mic, encoder, engine | recording the operator's voice is this path without transmitting; not offered by the API |
| `m17VoiceSetMixer(cb)` | adds PCM into each speaker block while the stream runs (beeps) | playback of decoded frames, while the stream runs |
| `m17VoiceSetMicGate(cb)` | sends a live mic block as silence | — |
| `m17VoiceSetTxData` / `SetRxData` | the 8 data bytes of a 1600 voice+data frame | not voice: the data half |
| `m17VoiceGetCounts/GetFec` | counters | the level of a message's frames, for its details |
| `m17VoiceSetTx1600` | the codec of the radio's own voice | the codec a recorded message would use |

What is missing:
1. A read-only tap on received codec frames (the 16 bytes of a type 2 frame, or the 8 voice bytes of a type 3 frame)
   before decoding. Without it the radio cannot keep a received message. The tap would sit inside `m17Voice.c`
   next to the Codec 2 decoder. This phase must not change the Codec 2 timing gate, so the tap is not built here.
2. A decode-without-stream path for playback: today decoding runs only inside the live receive stream. Playback
   needs the decoder driven from stored frames every 40 ms, on the audio callback's clock.
3. Persistence: the brief allows no flash writes, so a message would live in RAM and be lost at power-off.

## Sizes, airtime and memory

Codec 2 3200 keeps 16 bytes per 40 ms M17 frame (400 B/s). Codec 2 1600 keeps 8 bytes (200 B/s); the other 8 bytes
of a type 3 frame are data and are not kept. Airtime uses the formulas that match `docs/development/THROUGHPUT.md`
exactly:
- stream: 0.12 s (preamble, LSF, EOT) + 40 ms per frame;
- packet: 0.122 s + 40 ms per ⌈(bytes + 3) / 25⌉ frames, at most 821 data bytes per packet.

RAM headroom: 27,256 B in integration (211,456 - 184,200).

| Duration | Codec | Codec bytes | Share of RAM headroom | Sent as voice (stream) | As packets: count, airtime | As DATA ONLY: frames, airtime |
|---|---|---|---|---|---|---|
| 3 s | 3200 | 1,200 B | 4.4 % | 3.12 s | 2, 2.20 s | 75, 3.12 s |
| 3 s | 1600 | 600 B | 2.2 % | 3.12 s | 1, 1.12 s | 38, 1.64 s |
| 5 s | 3200 | 2,000 B | 7.3 % | 5.12 s | 3, 3.61 s | 125, 5.12 s |
| 5 s | 1600 | 1,000 B | 3.7 % | 5.12 s | 2, 1.88 s | 63, 2.64 s |
| 10 s | 3200 | 4,000 B | 14.7 % | 10.12 s | 5, 7.05 s | 250, 10.12 s |
| 10 s | 1600 | 2,000 B | 7.3 % | 10.12 s | 3, 3.61 s | 125, 5.12 s |
| 15 s | 3200 | 6,000 B | 22.0 % | 15.12 s | 8, 10.66 s | 375, 15.12 s |
| 15 s | 1600 | 3,000 B | 11.0 % | 15.12 s | 4, 5.33 s | 188, 7.64 s |
| 30 s | 3200 | 12,000 B | 44.0 % | 30.12 s | 15, 21.15 s | 750, 30.12 s |
| 30 s | 1600 | 6,000 B | 22.0 % | 30.12 s | 8, 10.66 s | 375, 15.12 s |

How to read the airtime columns:
- "Sent as voice": any M17 radio plays it as it arrives. It takes as long as the message, plus 0.12 s.
- "As packets": faster on paper, but each packet is its own transmission. The table leaves out key-up, CSMA and
  turnaround, which are hardware properties not measured here. The DM32 has one packet in flight at a time and a
  2.5 s packet limit. The receiver must also reassemble the packets and play them, which no M17 radio does today.
- "As DATA ONLY": no CRC per frame, so an end-to-end check is needed (see STANDALONE_DATA_ONLY_FEASIBILITY.md).

## Timing

| Step | Cost per 40 ms frame | Note |
|---|---|---|
| Keep a received frame | one 8 or 16 B copy (`m17l_vmsg_append`) | inside the receive path, beside the decoder: needs the tap above |
| Play a stored frame | one Codec 2 decode (3200: two 20 ms frames; 1600: one 40 ms frame) | the same decode the live receive path runs now; it must not run while a live call decodes |
| Record my voice | one Codec 2 encode | the PTT path's own cost; it must not change the Codec 2 timing gate |

The decoder is shared (`m17VoiceBenchEnter` already guards the codec bench against a live call). Playback would take
the same guard: no playback during a call, and a call that starts stops playback.

## Prototype in this phase

| Part | Where | Status |
|---|---|---|
| Store: fixed pool, packed messages, oldest finished message evicted for room, a message cut when the pool fills, delete with packing | `firmware/apps/m17l_vmsg.{h,c}` | IMPLEMENTED, HOST_VERIFIED |
| Unit test (43 checks: the table's sizes, byte-for-byte playback, eviction, cut, delete, limits, a zeroed store) | `tests/unit/test_m17l_vmsg.c` (`ctest -R m17l_vmsg`) | 43/0; ASan and UBSan clean; -Wall -Wextra -Wpedantic -Wconversion clean |
| Simulator screen: Messages > Voice messages (simulation), "Simulate a received message" (3, 5, 10, 15, 30 s at 3200 then 1600), each message's size, "new" and "cut", and the store's use | `m17link_ui.c` under `CONFIG_M17LINK_VMSG_SIM`; overlay `0306-m17link-voice-message-sim.patch`; `make run-m17l-vmsg` | SIMULATION_VERIFIED |

The simulator's frames are a byte pattern, not audio, and the screen says "SIMULATION. No audio is recorded or
played." on its first line.

Keeping it out of radio images, three ways:
1. `CONFIG_M17LINK_VMSG_SIM` has no switch in `config/features.mk`. Only the `uiSimVmsg` target sets it, and
   `config.h` stops the build if it is set without the prototype define.
2. `m17l_vmsg.c` compiles to nothing without `M17L_VMSG_PROTOTYPE`. The firmware build compiles every file of
   `m17link_apps/`, so this matters.
3. `build_profiles.sh` fails an image whose ELF holds any `m17l_vmsg_` symbol. Integration, experimental and
   daily pass the check.

Cost if it were built into firmware (radio compiler, `-Os`): 978 B of code. With the prototype's pool (6,144 B,
15 s of 3200 or 30 s of 1600) and table, the store is 6,352 B of RAM.

## Recommendation

| Option | Recommendation |
|---|---|
| Keep received voice in RAM (voicemail) | Possible. Needs the receive tap and the playback path, both next to Codec 2; plan a hardware phase for them |
| Record my voice and send it later as a voice transmission | Possible on the same paths; the send is an ordinary PTT transmission started by the operator, never automatic |
| Send recorded voice as packets or DATA ONLY | Not recommended: nothing receives it as voice today |
| Pool size | 6 KB (15 s at 3200 or 30 s at 1600) if Shahar wants it; RAM only, lost at power-off |

## Reproduce

```
cmake -S . -B build && cmake --build build -j && ctest --test-dir build -R m17l_vmsg --output-on-failure
firmware/scripts/sync_tree.sh && make -C firmware/_work/pr/tests/host run-m17l-vmsg
firmware/scripts/build_profiles.sh m17link-integration    # prints "no voice message prototype in the image: OK"
```
