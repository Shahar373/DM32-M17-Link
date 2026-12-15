<!-- SPDX-License-Identifier: MIT -->
# Voice message recording: feasibility (Phase 22A.8)

Evidence: **HOST** arithmetic and HOST codec runs. Nothing here records on, plays on, writes to or transmits from a
radio. Exact byte table: `research/audio-lab/results/storage.md` (`run_studies.py storage`).

## 1. Size per message (codec payload only, no container)

| Length | PCM 8 kHz 16-bit | Codec 2 3200 | Codec 2 1600 | 3200 / 1600 frames | 3200 M17 frames (40 ms) |
|---|---|---|---|---|---|
| 5 s | 80,000 B | 2,000 B | 1,000 B | 250 / 125 | 125 |
| 10 s | 160,000 B | 4,000 B | 2,000 B | 500 / 250 | 250 |
| 15 s | 240,000 B | 6,000 B | 3,000 B | 750 / 375 | 375 |
| 20 s | 320,000 B | 8,000 B | 4,000 B | 1,000 / 500 | 500 |
| 30 s | 480,000 B | 12,000 B | 6,000 B | 1,500 / 750 | 750 |
| 60 s | 960,000 B | 24,000 B | 12,000 B | 3,000 / 1,500 | 1,500 |

Rates: PCM 16,000 B/s, 3200 400 B/s, 1600 200 B/s. PCM is 40× (3200) and 80× (1600) larger. Overheads:

- Host container VMSG v1 (`host/sdk/python/m17link/voice_msg.py`): 24 B header with a CRC-32.
- Firmware store `m17l_vmsg`: a 20 B table entry (`m17l_vmsg_t`; 24 B with padding on 64-bit hosts).
- A flash record (see [STORAGE_INTERFACE.md](STORAGE_INTERFACE.md)) adds a 32 B header and a 4 B commit word.

The same arithmetic is checked in the firmware prototype's unit test (`tests/unit/test_m17l_vmsg.c`: 3, 5, 10, 15
and 30 s). The lab confirms frame counts from real encoder runs (`test_audiolab_codecs.py`).

## 2. What fits where

| Store | Capacity | 3200 | 1600 | Status |
|---|---|---|---|---|
| RAM pool `m17l_vmsg` (6,144 B, prototype) | 6,144 B | 15.36 s | 30.72 s | HOST-verified prototype, not linked into any firmware profile |
| Free heap reported on the radio (6,776 B) | not a store | – | – | HARDWARE (operator report); already needed by the firmware, **not available for messages** |
| One 4 KB flash sector, record format of STORAGE_INTERFACE §2 | 15 blocks × 256 B = 3,840 B | 9.6 s | 19.2 s | design only |
| RadioFoundry EEPROM "growth" sectors (4 × 4 KB, owned by RadioFoundry) | 61 blocks = 15,616 B | 39 s | 78 s | design only; **not free**, owned by RadioFoundry; see `docs/memory/EXTERNAL_FLASH.md §3` |
| PCM in RAM | – | – | – | **not feasible**: 5 s of PCM is 80,000 B, more than the radio's whole free RAM |

**Conclusion.** Store codec frames, never PCM. A 6 KB RAM pool covers short messages (≤ 15 s at 3200, ≤ 30 s at
1600). Anything longer, or anything that must survive a power cycle, needs external flash, which is the Phase 18
storage work (owned by the persistent-storage session). **No flash range is documented as free**
(`docs/architecture/STORAGE.md §1`); Phase 22A does not choose one.

## 3. 3200 or 1600 for stored messages

| | 3200 | 1600 |
|---|---|---|
| Quality (HOST, synthetic speech, radio-fx) | STOI 0.865 | STOI 0.844 |
| In noise (office 10 dB / outdoor 5 dB, reference) | 0.744 / 0.710 | 0.705 / 0.650 |
| Bytes for 30 s | 12,000 | 6,000 |
| Radio CPU (from the audit, mixed categories) | decode 14.7 ms per 20 ms (third-party HARDWARE) | decode on the radio unresolved (K1) |

For a stored message the CPU deadline is softer than for live voice (playback can buffer), so 1600 decode timing is
less critical. Recommendation: **record in the codec the link uses** (no transcoding), and when the radio itself
records a message for later sending, prefer **3200 up to 15 s**, **1600 for 15–60 s**. Owner listening has to
confirm 1600 is acceptable before that is a default (HARDWARE_VALIDATION_PLAN H-22A-1).

## 4. Recording pipeline proposal (no TX)

```
mic ADC (8 kHz) → upstream HPF/limiter → [optional soft limiter, IR-22A-3] → codec encode (20/40 ms)
  → frame queue → m17l_vmsg_append (RAM) → [Phase 18: flush to flash record] 
playback: flash/RAM frames → codec decode → speaker buffer
```

- Recording is a local action. It never keys the transmitter; sending a stored message is a separate, explicit
  operator action through the existing TX path and its existing guards (not part of this phase).
- Preprocessing (from [AUDIO_PROCESSING.md](AUDIO_PROCESSING.md)): peak normalisation + soft limit is cheap and
  helps; spectral noise reduction is not recommended.
- Maximum length: 60 s per message is the upper bound studied; the store decides the real limit.
- Power loss during recording: the message ends at the last committed frame block (see STORAGE_INTERFACE §4).

## 5. Lab support

The lab's export writes WAVs and the report, not raw codec frames. Raw frame export for storage tests is a follow-up
(KNOWN_ISSUES.md, KI-22A-9). The byte counts
above come from `run_codec(...).bits`, which is exactly what a store would keep.

## 6. Not verified

- Write time and wear for message records on the radio's flash (Phase 18).
- 1600 encode timing on the radio (never measured).
- Whether the owner finds 1600 acceptable for messages (listening, H-22A-1).
