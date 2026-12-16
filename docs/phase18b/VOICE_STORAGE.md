# Phase 18B.5: voice message storage

**Label: SIMULATION.**
- The measurements come from storing real-sized records in the M17P store on synthetic flash.
- Results: `research/storage/results/phase18b/voice.{txt,json}`, from `m17b_campaign voice`
  (ctest `m17b_voice`).
- Device times are **estimates** (0.7 ms per page program, 45 ms per erase, 21 MHz reads).

**Out of scope, as the brief requires:**
- sending voice recordings;
- encryption.

The store keeps codec frames. It never transmits them.

## 1. Bytes per second

| Codec 2 mode | Frame | Bytes/s | 5 s | 10 s | 15 s | 30 s | 60 s |
|---|---|---:|---:|---:|---:|---:|---:|
| 1600 | 8 B / 40 ms | 200 | 1,000 | 2,000 | 3,000 | 6,000 | 12,000 |
| 3200 | 8 B / 20 ms | 400 | 2,000 | 4,000 | 6,000 | 12,000 | 24,000 |

Source: `research/audio-lab/results/storage.md` (encoder frame counts × frame bytes). Session 3 to confirm
(IR-18A-8).

## 2. Flash used per clip (record overhead)

A clip is a blob: chunk records of one append each, plus one meta record. Each record carries a 24-byte header and
is padded to the commit unit.

| Clip | Append 256 B | Append 1 KiB | Append 2 KiB |
|---|---:|---:|---:|
| 1600, 5 s | 1,224 B (+22.4 %) | 1,128 B (+12.8 %) | 1,128 B (+12.8 %) |
| 1600, 15 s | 3,480 B (+16.0 %) | 3,192 B (+6.4 %) | 3,160 B (+5.3 %) |
| 1600, 60 s | 13,600 B (+13.3 %) | 12,480 B (+4.0 %) | 12,288 B (+2.4 %) |
| 3200, 15 s | 6,864 B (+14.4 %) | 6,288 B (+4.8 %) | 6,192 B (+3.2 %) |
| 3200, 60 s | 27,104 B (+12.9 %) | 24,864 B (+3.6 %) | 24,480 B (+2.0 %) |

**Recommendation: 1 KiB appends.**
- At Codec 2 1600, one append is 5.1 s of audio (2.6 s at 3200), so the recorder needs a 1 KiB RAM buffer.
- 2 KiB saves only 1–2 % more and doubles that buffer.

## 3. Clips that fit (1 KiB appends)

| Area | 1600 × 5 s | 1600 × 15 s | 1600 × 30 s | 1600 × 60 s | 3200 × 15 s | 3200 × 60 s |
|---|---:|---:|---:|---:|---:|---:|
| 64 KiB | 45 (18) | 15 (6) | 7 (3) | 4 (1) | 7 (3) | 1 (0) |
| 128 KiB | 93 (39) | 31 (13) | 15 (6) | 8 (3) | 15 (6) | 4 (1) |
| 256 KiB | 189 (81) | 63 (28) | 31 (14) | 17 (7) | 31 (14) | 8 (3) |
| 512 KiB | 381 (165) | 127 (57) | 63 (28) | 34 (14) | 63 (28) | 16 (7) |
| 1 MiB | 765 (333) | 255 (115) | 127 (58) | 69 (29) | 127 (58) | 33 (14) |

How to read the table:
- The first number is an area used **only** for voice.
- The number in brackets is with the default contract quota (voice 35 % of usable space).
- Total minutes stay nearly constant across clip lengths: about 3.8 min per 64 KiB at 1600, and 1.9 min at 3200.

**Recommendation for a 256 KiB application area:**
- Codec 2 1600 for recordings (the contract default `rec_codec`).
- A 30 s maximum (`rec_max_s` default).
- Result: 14 clips of 30 s under quota, about 7 minutes in all.
- Live voice keeps Codec 2 3200 (`voice_codec` default).

**Comparison with Phase 18A:**
- The model `capacity_measured.txt` gave the same counts at 5 s and 60 s, and differs by ±1 clip at 30 s.
- It used a different chunking. The numbers above are measured with the chunking the contract recommends.

## 4. Behaviour checked

| Check | Result |
|---|---|
| Interrupted recording: 15 s clip, a power cut at each of its 88 device operations (prefix and scattered tears: 176 cuts) | The clip is **absent** after every cut (it only appears at commit); other data intact; 0 bad states |
| Cancel | The space is reclaimed: free bytes back to the value before recording |
| Independent deletion | Deleting one clip leaves the others byte-exact |
| Retention | 53 clips of 30 s recorded into the quota; 49 oldest deleted by `voice_make_room`; all 14 favorites kept |
| Fragmentation | 96 KiB store, text and voice interleaved, every other clip deleted; then a 60 s clip at 3200 records; 1 GC run; worst append 67 ms estimated |
| Clip and message link | A clip may name a message id and a station; deleting a conversation deletes its messages, not its clips. Clips are deleted on their own |
| Id floor | A new clip id is always above every deleted one (META 2, written before the delete) |
| Stored flags | Only favorite, unheard, cut and local. No "send later" flag exists (S3) |

## 5. Timing for the recorder (estimated)

| Item | Time |
|---|---|
| One 1 KiB append, no GC | 4 page programs ≈ 3 ms + read-back |
| One 1 KiB append, with GC (fragmented store) | worst seen 67 ms estimated; up to 400 ms + copy with a worst-case erase (FLASH_DATASHEETS 1) |
| Time to fill one append buffer | 5.1 s at 1600; 2.6 s at 3200 |

**Rule** (IR-18A-8, restated in IR-18B-7):
- The recorder fills a RAM buffer in the audio path.
- The storage task appends it later.
- Erases and GC never run while a frame is due.
- With two 1 KiB buffers, a 400 ms stall loses no audio at either rate.

## 6. Not verified

- Real Codec 2 frame sizes in the firmware's encoder (Session 3).
- Real program and erase times on the fitted part (HARDWARE_VALIDATION_PLAN H-18B-4).
- Playback from flash while receiving: not modelled. The read rate needed is 200–400 B/s, so it is far below the SPI
  bus.
