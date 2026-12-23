<!-- SPDX-License-Identifier: MIT -->
# M17Link HD: better voice and data over the DM-32UV's radio

Feasibility study and offline prototype, 2026-12-22. Everything is **research**: HOST measurements, SIMULATION and estimates. No radio was flashed or keyed, no SDR was connected, and no production file changed.
Standard M17 stays exactly as it is.

## Result

1. **Better voice fits today's signal.** IMBE at 4400 bit/s goes into M17's 4800 symbols/s with the same bandwidth and, with a stronger code, 0.6 dB *better* sensitivity. Late entry and callsigns are kept
   (identity every 400 ms), which the FP2.1 study thought impossible.
2. **It would cost the radio less than Codec2**: about a quarter of the processor time (estimate) and less memory. Physically about 30–35 KB of 141 KB free flash (but FP2.1's 85 % planning limit leaves only 6,268 B of flash and 585 B of RAM: see [Phase 2](phase2/README.md)).
3. **More bandwidth is not available on this radio.** It cannot send faster than 4800 symbols/s and cannot receive much above 6000. Every faster waveform is a NO-GO on the DM32.
4. **Data gains most on weak links.** A CRC per 40 ms frame with selective repeat is 3 to 6 times faster than M17 packets + APL at a weak signal, 1.4 times at a strong one.
5. **Automatic adaptation is not worth building**: the usable rates lie within 2 dB, and a fixed choice does as well or better.
6. **A speech recogniser understands IMBE better than Codec2 in Hebrew**: 23 of 32 clips improve, median gain 8 points of character error rate (mean 21, inflated by breakdowns). English: little change.
   This is a machine's score, not a listening result.

**Recommendation:** continue with one candidate, **IMBE 4400 + K=7 framing**, but let people listen first. If Hebrew listeners do not prefer it, stop. HD changes nothing for other M17 users: it is a private mode only two such
radios understand.

## GO / NO-GO

"GO" means: worth the next, still offline or bench-only, stage. Nothing is approved for transmission.

| Subject | Verdict | Main reason | Evidence |
|---|---|---|---|
| **HD LIVE, IMBE 4400** | **GO** to listening test, legal check, timing build | fits bits, bandwidth, memory | SIMULATION, sizes measured |
| HD LIVE, MBE 2400 (long range) | conditional | +2.4 dB; Hebrew quality doubtful | SIMULATION |
| HD LIVE, AMR-NB 4.75 | NO-GO on the DM32 | encoder stack 6 KB, 85 KB flash, patents unconfirmed | proxy, sizes measured |
| HD LIVE with the FP2.1 paper frame or P25 block codes | NO-GO | the K=7 frame is better | SIMULATION |
| **HD DATA through Gateway or Studio** | **GO** to the next stage | large gain on weak links | SIMULATION |
| HD DATA on the handheld: text, position | conditional | needs sender, screen, receipts policy | calculation |
| HD DATA on the handheld: voice messages | NO-GO | no confirmed flash; product decision | code audit |
| The same repeat scheme inside standard M17 streams | conditional | no modem change; helps only weak links | SIMULATION |
| Any waveform above 4800 symbols/s, or wide deviation | NO-GO on the DM32 | hardware path | source code, SIMULATION |
| Automatic adaptive link | NO-GO now | no benefit | SIMULATION |

By profile and codec: [PERFORMANCE_PROFILES](PERFORMANCE_PROFILES.md). By waveform: [VARIABLE_BANDWIDTH_RESEARCH](VARIABLE_BANDWIDTH_RESEARCH.md).

![Framing](docs/hd_live_fer.png)

## Documents

| | |
|---|---|
| [DATA_ONLY_AUDIT](DATA_ONLY_AUDIT.md) | what "DATA ONLY" does today and why FP2 leaves it out |
| [HD_LIVE_PROTOCOL](HD_LIVE_PROTOCOL.md) · [HD_DATA_PROTOCOL](HD_DATA_PROTOCOL.md) | the two experimental protocols |
| [CODEC_COMPARISON](CODEC_COMPARISON.md) | quality, errors, licences |
| [RESOURCE_BUDGET](RESOURCE_BUDGET.md) · [AIRTIME_ANALYSIS](AIRTIME_ANALYSIS.md) | what it costs |
| [HARDWARE_RF_LIMITS](HARDWARE_RF_LIMITS.md) | what the DM32 can send and receive |
| [VARIABLE_BANDWIDTH_RESEARCH](VARIABLE_BANDWIDTH_RESEARCH.md) · [MODULATION_COMPARISON](MODULATION_COMPARISON.md) · [LINK_BUDGET_AND_RANGE](LINK_BUDGET_AND_RANGE.md) | rates, bandwidth, range, spectrum rules |
| [ADAPTIVE_LINK_PROTOCOL](ADAPTIVE_LINK_PROTOCOL.md) · [PERFORMANCE_PROFILES](PERFORMANCE_PROFILES.md) | choosing a mode |
| [HARDWARE_VALIDATION_PLAN](HARDWARE_VALIDATION_PLAN.md) | the order of tests for two DM32s |

## Listen
Open `listening/index.html` in a browser (works offline): 4 Hebrew and 4 English items, blind, equal loudness. Rate first, then press Reveal. `key.json` holds the answers; do not open it before.

## Roadmap

| Stage | Content | Needs | Stop if |
|---|---|---|---|
| 1 | listening test with Hebrew speakers; legal check | people, no radio | no preference for IMBE, or a legal obstacle |
| 2 | framing and decoder in C, bit-exact to `vectors/`; fuzz tests | computer | – |
| 3 | separate research profile, receive only, size and stack gate; raw-frame mode for the host | computer | gate fails |
| 4 | timing on the radio without RF; receiver model checked against real samples | radio, owner's approval | deadline missed |
| 5 | conducted tests into dummy loads | two radios, attenuators, approval | over 1 dB worse than M17 |
| 6 | decision: product feature, or stop | owner | |

Independent of all this and useful now: improving the standard Codec2 encoder, which every M17 station would hear.

## What is not known
- How people rate the codecs. No listening result exists.
- Processor time on the DM32: only scaled estimates.
- The real IF filter, turnaround time, and emission of anything but M17.
- Whether other makers' M17 radios stay silent.
- The simulation uses ideal symbol timing in the error curves; the complete receiver (`hdlab/hdrx.py`) is tested, but its loss was not measured separately.

## Reproduce
`./run_all.sh` lists every step and its requirements. Quick check, no codec needed:

```bash
python3 -m pytest -q research/m17link-hd-voice-data/tests
```

| Folder | Content |
|---|---|
| `hdlab/` | prototype: waveforms, coding, frames, receiver, transfer, adaptation, codec wrappers |
| `bench/` | one script per result |
| `results/` | machine-readable results; each file states its label |
| `vectors/` | golden vectors, protocol version 1 |
| `tests/` | 59 regression and negative tests |
| `_work/` | downloads and builds, never committed |
