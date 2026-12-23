<!-- SPDX-License-Identifier: MIT -->
# Phase 2: the HD voice receiver in C, in a radio image, and on a computer

**Nothing here has run on a radio.** No flashing, no RF. HD LIVE stays experimental version 1: [HD_LIVE_PROTOCOL](../HD_LIVE_PROTOCOL.md).

| Label | Meaning |
|---|---|
| **BUILD** | read from a CK803S image linked by the project's own compiler and scripts |
| **HOST** | C or Python run on a computer |
| **SIMULATION** | the radio's receive code on a computer, fed with synthetic samples |
| **HARDWARE** | none yet |

## Answer

1. **A receive-only image with HD voice beside standard M17 builds and fits**: 569,072 B of flash (63.2 %), 164,648 B of RAM (77.9 %), every stack fits. BUILD
2. **The receiver costs 16,832 B of flash and 144 B of RAM.** It decodes in Codec2's workspace instead of having its own. BUILD
3. **It cannot be added to FP2.1 as it stands.** RAM would fit (441 B left of 585), but flash would be 10,552 B over the 85 % planning limit. BUILD
4. **Standard images are unchanged**: four existing profiles are byte-identical with and without this branch (built at the same commit, because the commit time is part of an image). BUILD
5. **Near the threshold HD delivers fewer frames than M17 in the radio's real receive chain**, not more as Phase 1's ideal-timing model suggested. SIMULATION
6. **Open before hardware**: patent and codec licence review, processor time on the radio, and a source of HD signals.

## What was built

| Part | Where |
|---|---|
| Framing, K=7 Viterbi, call state machine (portable C, integers only) | `firmware/rf_tree/core/m17hd/m17hd_code.c`, `m17hd_rx.c` |
| Combined M17 + HD receive mode | `m17hd_air.c` |
| Voice queue, IMBE decoding in the shared workspace, speaker stream | `m17hd_voice.c` |
| Timing: bench and live counters | `m17hd_bench.c`, `m17hd_view.c` |
| Hooks into RadioFoundry, all behind switches that are off by default | `firmware/overlays/1900-hd-voice-rx-research.patch` |
| Profiles and link checks | `firmware/scripts/build_profiles.sh`: `m17link-hd-ref`, `m17link-hd-rx`, `m17link-hd-bench` |
| Host builds, test transmitter (host only), fuzzer | `native/` |
| Independent receiver for IQ samples | `hdsdr/`; since FP3 its code is `sdr/m17link_sdr/hd_rx.py` |

## Resources

### Built images

| Image | Flash | RAM | HD adds |
|---|---:|---:|---|
| m17link-hd-ref: receive only, no HD | 552,240 | 164,504 | – |
| **m17link-hd-rx** | **569,072** | **164,648** | **+16,832 flash, +144 RAM** |
| m17link-hd-bench: also the encoder, for timing | 574,688 | 171,760 | +5,616 flash, +7,112 RAM more |

### Against the planning limit (85 %: 765,952 B flash, 179,737 B RAM)

| Image | Flash left | RAM left |
|---|---:|---:|
| FP2.1 today | 6,268 | 585 |
| FP2.1 + HD receiver (throwaway build, not a profile) | **−10,552: over** | 441 |
| m17link-hd-rx | 196,880 | 15,089 |

The chip's physical limits (901,120 and 211,456 B) are higher, but that room is **not** an approved budget. The FP2.1 figure is measured with its transmit
code in place and the switch rules bypassed for that one build. It is receive only: an HD transmitter would cost more.

### Stacks (static analysis, bytes free)

| Task | hd-ref | hd-rx | FP2.1 | FP2.1 + HD |
|---|---:|---:|---:|---:|
| radio | 680 | 668 | 716 | 712 |
| audio (runs the IMBE decoder) | 1,620 | 1,620 | 1,620 | 1,620 |
| dmr (runs the framer and Viterbi) | 700 | 700 | 688 | 696 |
| ui / host | 428 / 1,016 | 428 / 1,016 | 640 / 1,228 | 640 / 1,228 |
| idle (the least) | 120 | 120 | 120 | 120 |

The three profiles have floors in `firmware/stack_floors.json`. Differences of a few bytes come from inlining.

## Shared codec memory

| Memory | Size | Use |
|---|---:|---|
| Codec2 workspace, `codec_mem` | 6,320 B | M17's decoder, or IMBE's: 3,448 B laid over it |
| Rest of the receive session's block (7,168 B lent by the vocoder) | 3,312 B | HD receiver state, Viterbi work and voice queue |
| New static RAM | 144 B | counters, times, stream state |

- **One owner at a time.** HD uses the claim that already protects the codec bench. A session is on one channel, so M17 and HD calls follow each other.
- **M17 wins.** While M17's last blocks play, HD waits and its queue holds 320 ms. If M17 never lets go, HD drops frames.
- **Handing back.** Codec2's decoder is initialized again afterwards, as after the bench.
- **Checked:** guard words on both sides stay intact, claims equal releases, and mixed M17/HD/packet sequences play completely. SIMULATION
- **Not possible this way:** encoding and decoding at once, or IMBE and Codec2 at once. The encoder needs a further 2,860 B of state and work.

## No transmit path

`CONFIG_M17LINK_NO_TX_PATH` removes the M17 transmit engine, both voice encoders, the modem's transmit start and the board's drive control. The build fails if
any of them is linked, and HD_RX cannot be built without it. The board's `tx()` is the existing 4-byte stub.

**What remains:** upper-layer FM and DMR routines, and abort and end routines, are still in the image because receive code refers to them. They end at the
stub and at the checks that refuse transmission. So the image has no *working* transmit path, but it is not free of every function with "tx" in its name.

## Results

### Compatibility and loopback

| Check | Result | Label |
|---|---|---|
| Golden vectors: C encodes and decodes the Python prototype's frames | bit-exact | HOST |
| C Viterbi against Python on noisy input, failures included | equal | HOST |
| Speech → IMBE → HD frames → FM → radio chain → speaker samples | identical to the codec alone, sample for sample | SIMULATION |
| Fuzzing with ASan and UBSan, 20,000 rounds | no fault, no call from random data | HOST |
| Radio chain and `hdsdr` on the same signal | same frames, same callsign | SIMULATION |

### Noise (240 calls of 40 frames a point; `results/hd_live_sweep.json`)

| C/N0, dB-Hz | HD frames good | M17 frames received, M17-only mode | … in the combined mode | HD named by its header |
|---:|---:|---:|---:|---:|
| 52 | 99.9 % | 100.0 % | 100.0 % | 100 % |
| 50 | 98.8 % | 99.8 % | 99.8 % | 99 % |
| 48 | 96.3 % | 97.2 % | 97.2 % | 95 % |
| 47 | 90.5 % | 92.6 % | 92.4 % | 88 % |
| 46 | 78.9 % | 83.7 % | 83.5 % | 72 % |
| 45 | 54.2 % | 69.3 % | 69.3 % | 49 % |
| 44 | 8.4 % | 46.7 % | 46.5 % | 15 % |

- **The columns are not the same measure.** M17's receiver passes on every frame, right or wrong. HD counts only frames its decoder accepts.
- **Phase 1's 0.6 dB advantage is therefore not confirmed.** It compared wrong bits with ideal timing. Here finding and holding the signal matters as much.
- The combined mode costs standard M17 at most 0.3 percentage points. Single events near the threshold can differ; at 60 dB-Hz every event is equal.
- M17 receivers heard **no** M17 voice, packet or link setup in 1,680 HD calls.

### Behavior

| Case | Result (SIMULATION) |
|---|---|
| Joining late | silent for 9 to 10 frames (400 ms), then named and heard |
| Up to 60 ms lost | concealed, call goes on |
| 160 ms lost | may end the call; it returns by late entry |
| Carrier ±600 Hz, clock ±20 ppm, every sampling phase | received |
| Retune in a call | ends cleanly, starts again by late entry |
| M17 call starting on top of an HD call | HD ends; up to 7 of 41 M17 frames lost |

## Two faults found and handled

1. **A sync word by chance ended HD calls.** RadioFoundry's framer accepts a sync anywhere after one missed frame. HD now waits for the third, and HD's words
   cannot take over an open M17 call before then.
2. **A latent fault in RadioFoundry's soft modem.** A chance sync could leave an offset beyond the modem's own limit after its lock ran out. The modem then found
   no sync, and a whole M17 call was lost: 3 of 1,200 calls at 46 and 48 dB-Hz in the combined mode, none of the same calls in M17-only mode; none of 2,000 after the fix. Fixed under the HD switch
   only, to keep standard images unchanged. The code is shared, so **standard M17 may be exposed too, more rarely**. Worth its own fix and review.

## Timing instrumentation

| Lines in debug-link view `m17_rx` | Content |
|---|---|
| `hd.hdr_us`, `hd.frm_us`, `hd.dec_us` | mean and maximum: header, voice frame, 20 ms of IMBE decoding |
| `hd.frm_late`, `hd.dec_late` | frames over 10 ms; decodes of 20 ms or more (a missed audio deadline) |
| `hd.modem_us` | the soft modem's work in its time span |
| `hdb.*` (bench image) | cycles for encoder, decoder and Viterbi; checksums; stack left |

Times include interruptions by other tasks. The radio's checksums must be `hdb.bits_crc=4c7d356d` and `hdb.pcm_crc=7e1e75e5` with `hdb.vit_ok=1`; then it computes what
this computer computes. **There are no DM32 times yet**: Phase 1's milliseconds are estimates.

## The independent receiver

`python -m hdsdr FILE --wav OUT.wav` decodes an IQ recording to JSON events and speech. It was written from the protocol document, shares no receive code with the
prototype or the C port, and takes samples in any chunk size at 48 kHz to 2 MHz. `decode()` accepts any `m17link_sdr` source, so an RSP1B needs no new decoder, but
only recordings and synthetic signals have been used. The final WAV step uses the project's IMBE library.

## Licensing

| Item | State |
|---|---|
| New code | MIT, SPDX headers |
| IMBE codec (RadioFoundry `core/mbe`) | MIT, with tables from mbelib under ISC. Keep `core/mbe/THIRD_PARTY` and `LICENSES/ISC.txt` with any image or source |
| IMBE patents | reported expired by secondary sources only. **Legal review open** |
| AMBE+2 | not used, not linked by this work |
| Codec2 port `c2fx`, already in the project | the licence question on its tables stays open (IR-22A-6) |

Images are not distributed from this branch. **Do not redistribute one until the review is done.**

## Repeat it

```bash
firmware/scripts/build_profiles.sh m17link-hd-ref m17link-hd-rx m17link-hd-bench
```

```bash
sh research/m17link-hd-voice-data/native/build.sh
```

```bash
python3 -m pytest -q research/m17link-hd-voice-data/tests
```

Next step, only after approval: [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md).
