# Test report

**Date:** 2026-12-13. **Commit:** branch `claude/stoic-goldberg-go1z0c`.

**Host:** Linux container with 4 vCPU (Intel Xeon @ 2.1 GHz), gcc 13, Python 3.12/3.13, PySide6 6.12.1 offscreen.
Phase 3 (Alpha 0.1) results are in this report; rows marked *(Phase 3)* are new or re-run.

**Every result here is HOST, SIMULATION or BUILD. No hardware measurements exist yet.**

## Phase 7 (2026-12-13): integration closure, first operational candidate

**Phase 7 tested commit: `cfffec67003bd5f938c8f85a3bb946b813d25bb7`** (`cfffec6`). The later commit `6155763` changes
only the top-level `CMakeLists.txt` (no E2E harness on Windows); no firmware source changed after `cfffec6`.

Images built by `firmware/scripts/wsl_build_kit.sh --commit cfffec6… --relink --export` on a clean clone. They are
build results, not hardware results:

| Image | Size | sha256 (at `cfffec6`) |
|---|---|---|
| `m17link-daily/rfoundry_dm32.bin` | 659,576 B flash (73.20 %), 181,616 B RAM (85.89 %) | `ae0c52840217ab072335f872d17a5d6ea56ec6d1d1fbb2119d5f36b14c79dcf3` |
| `m17link-experimental/rfoundry_dm32.bin` | 659,580 B (73.20 %), 181,616 B (85.89 %) | `010e4c4777deb308bacc88302f2545d640024dddced3aa2158a227152b31e1c1` |

A build at another commit gives another hash: the build stamps the commit's time.

| Suite | Result | Label |
|---|---|---|
| Build kit (`wsl_build_kit.sh`, clean clone, pinned toolchain and RadioFoundry) | rc 0: both images, TX guard / 1600 / KISS link checks OK, `SHA256SUMS.txt`, stack check, offline preflight `--release-only --rxtx` GO for both, relink kit 319 objects rebuilt identical | BUILD_VERIFIED |
| Static stack check (both images) | every task fits; free: start-up 1,544, host 968, input 396, radio 680, UI 428, audio 1,620, dmr 708, dmrrf 452, gps 988, timer 532, idle 120, irq 1,496 B | BUILD_VERIFIED |
| `test_m17l_apps` (C, also under ASan + UBSan): adds the log-structured store (600 saves, wear 63–64 erases per sector; 2,487 power cuts at every write and erase step: 2,467 kept the old image, 20 the new, none lost both; migration; foreign data; the area guard) and the ring high-water marks | 226,718 checks, 0 failures | HOST_VERIFIED |
| ctest, release build with SP5WWP and Codec 2 (incl. `m17l_e2e`) | 8/8 passed | HOST_VERIFIED |
| ctest, ASan + UBSan | 6/6 passed | HOST_VERIFIED |
| End-to-end voice+data (`tests/e2e/m17l_e2e.c` → IQ → independent decoders SP5WWP and `tools/e2e/indep_rx.py`) at CNR 30, 15 and 10 dB | 38 checks, 0 failures | SIMULATION_VERIFIED |
| pytest `tests` (incl. Messenger live client, history schema 2 with migration and damaged-file recovery, Studio Messenger view, `c1a_report.py`) | **229 passed, 0 failed** | HOST/SIMULATION_VERIFIED |
| M17 conformance harness | 969 pass, 0 fail, 0 skip, 0 error, 17 info | HOST_VERIFIED |
| RadioFoundry host tests, PR 1593 + overlays 0001–0006 (`make run`) | rc 0, 0 failures | HOST_VERIFIED (upstream tests) |
| RadioFoundry `run-ui` (30 M17Link app flows incl. the scope-off screen) and `uiSim --layout` | pass; 11,975 screens, 0 layout problems | SIMULATION_VERIFIED |

Known build warning: `-Wformat-truncation` at `m17l_rf_glue.c:306` (the per-task health key). The `snprintf` is
bounded and task names fit the buffer; the warning is GCC's worst case for the name field.

CI: Windows jobs failed from P7-2 to `cfffec6` because `tests/e2e` uses POSIX `clock_gettime`; `6155763` builds it on
POSIX hosts only. The linux, firmware, sanitizer and codec2-research jobs passed at `bfbd40e`.

## Phase 6 (2026-12-12): unified RX+TX firmware and standalone apps

| Suite | Result | Label |
|---|---|---|
| `test_m17l_apps` (C, ASan + UBSan: VD protocol incl. fuzzed decoder, messenger, record store, link tester, band scope, service rings, the responder's confirmation and rate limits) | 200,729 checks, 0 failures | HOST_VERIFIED |
| ctest | 7/7 passed | HOST_VERIFIED |
| pytest `tests` (incl. `tests/sdk/test_health.py`, `test_vdata.py`, Studio apps panels) | **212 passed, 0 failed** | HOST/SIMULATION_VERIFIED |
| RadioFoundry host tests, PR 1593 + overlays 0001–0006, incl. the TX-authorization regression `m17linkTxGuardTest` (host can never clear TX inhibit, one Remote TX permission for every host path, no register writes) | exit 0, 0 failures | HOST_VERIFIED (upstream tests) |
| RadioFoundry `run-ui` incl. 27 new `uiSimApps` flows (Messages, compose, quick reply, stations, Link test with the responder question, Radio health, Band scope), all earlier M17 host link checks; `uiSim --layout` | pass; 11,975 screens, 0 layout problems | SIMULATION_VERIFIED |
| `m17link-daily` (csky-elf-gcc 14.2.0, fresh tree) | 655,884 B flash (72.79 %), 181,088 B RAM (85.64 %); stack check: every task fits (free: host 880, radio 680, UI 412, audio 1,620 B); TX guard, Codec 2 1600 and KISS link checks OK | BUILD_VERIFIED |
| `m17link-experimental` (+ Band scope) | 658,860 B (73.12 %), 181,576 B (85.87 %); same stack and link checks | BUILD_VERIFIED |
| Before the apps (`m17link-daily`, Phase 5B consolidation) | 603,448 B, 173,832 B; free host 1,016 B, UI 428 B | BUILD_VERIFIED |
| `m17link_preflight.py --rxtx --release-only` + `check_fw_report` on both images | GO | BUILD_VERIFIED |
| LGPL relink kit (`make_relink_kit.sh m17link-daily`) | 317 objects; relinked image byte-identical to the built one | BUILD_VERIFIED |

Stack figures are static (call graph + `-fstack-usage`), not measured on the radio. Nothing was flashed or
transmitted; no result above is a hardware measurement, and none says anything about real-time behaviour on the DM32.

## Summary
| Suite | Result | Label |
|---|---|---|
| `test_core` (C) | 1233 checks, 0 failures | HOST_VERIFIED |
| `test_kiss` (C, includes fuzzing of the decoder and stream/control parsers) | 13,841 checks, 0 failures | HOST_VERIFIED |
| `test_tnc` (C, TNC state machine) | 37 checks, 0 failures | HOST_VERIFIED |
| `test_onair_host` (C, plugin loaded with dlopen by a stand-in host; 50 voice frames → 50 × 320 samples) | 17 checks, 0 failures | HOST_VERIFIED |
| `test_m17link_port` (C, the firmware host port: sessions, arming, queues, host streams) *(Phase 3)* | 52 checks, 0 failures | HOST_VERIFIED |
| ctest | 5/5 passed | |
| ASan + UBSan (core, KISS, TNC, port, plugin) *(Phase 3: ctest 5/5)* | clean | HOST_VERIFIED |
| Valgrind memcheck *(Phase 3)*: CLI decode of stream and packet IQ, test_tnc, test_m17link_port, test_kiss, test_core | 0 errors, no leaks | HOST_VERIFIED |
| Valgrind on test_onair_host *(Phase 3)* | 80 reports from one context, all inside the **system** `libcodec2` `codec2_encode_3200` (uninitialised read on its own stack); none in this project's code | external finding |
| aarch64 (Pi 5 stand-in: cross gcc + qemu-user) *(Phase 3)* | ctest 5/5; decode of 3 synthetic captures byte-identical to x86-64 | SIMULATION_VERIFIED (emulated) |
| pytest `tests` *(Phase 3)* | **165 passed, 0 failed** | |
| ↳ test_pipeline | 22 (CLI gen → decode, IQ, voice 3200/1600, AWGN, sync loss, voice continuity, data trust across resyncs) | HOST/SIMULATION_VERIFIED |
| ↳ test_kiss | 19 (SDK, simulated TNC, safety rules) | SIMULATION_VERIFIED |
| ↳ test_ui_mock | 51 (navigation, safety, screenshot regression) | SIMULATION_VERIFIED |
| ↳ test_studio | 15 (all nine tabs, CPS v2, backup/restore) | HOST_VERIFIED |
| ↳ test_analyzer *(Phase 3)* | 8 (SigMF analyzer: modes, damaged files, wrong sample rate detected, offset, noise) | SIMULATION_VERIFIED |
| ↳ tests/sdk *(Phase 3)* | 40: test_apl 12, test_bearer 13, test_ipnet 11, test_webstatus 4 | SIMULATION_VERIFIED |
| ↳ test_onair_manifest | 3 | HOST_VERIFIED |
| ↳ test_replay | 7 (SigMF cf32/ci16/ci8/cu8, 1.92 MS/s, centre-frequency tuning) | SIMULATION_VERIFIED |
| Official m17-conformance f11283b | **969 pass, 0 fail, 0 skip, 0 error, 17 info** | HOST_VERIFIED |
| `m17kiss.py --sim selftest` | PASS | SIMULATION_VERIFIED |
| RadioFoundry host tests on PR 1593 + overlays 0001 + 0002 *(Phase 3 final run)* | full suite incl. the KISS port tests and the new `hostlinkModeTest` (419 checks: KISS, PPP, CPS and Debug Link on one UART), exit 0, 0 failures | HOST_VERIFIED (upstream tests) |
| RadioFoundry `run-ui` (uiSim) incl. 14 M17 host link checks (port protocol, streams); `uiSim --layout` *(Phase 3)* | pass; 11,975 screens, 0 layout problems; a planted wrong expectation fails as it should | SIMULATION_VERIFIED |
| Firmware profiles (csky-elf-gcc 14.2.0) *(Phase 3)* | 10/10 built (new: daily-rx-only-novoice), 0 warnings; stack check passes; TX-stub check (RX-only), KISS-link check and no-c2fx check (novoice) pass | BUILD_VERIFIED |
| Voice quality regression (`voice_quality.py --quick`) | pass (c2fx vs reference within 0.5 dB; CNR ≥ 10 bit-exact) | HOST_VERIFIED |
| Synthetic SigMF recordings (`make_recordings.py --check`) | 9/9 decode as expected | SIMULATION_VERIFIED |
| Independent cross-check vs SP5WWP tools (separate process) *(Phase 3: + packet mode)* | A, B (stream, both directions), C, D (packet, both directions, baseband and IQ) PASS ([CROSSCHECK.md](CROSSCHECK.md)) | HOST_VERIFIED (synthetic) |
| Soak, fuzz, saturation, leaks *(Phase 3, `tools/soak/soak.py`)* | all six phases PASS (below) | SIMULATION |
| UI responsiveness under load *(Phase 3)* | p95 60.7 ms, max 93.2 ms (budget 100 ms), 0 events dropped | HOST (offscreen Qt) |
| Windows (MinGW cross) | core DLL, CLI, tests and plugin DLL built, 0 warnings; x64 zip package, imports checked; **not executed** | BUILD_VERIFIED |
| Windows MSVC (CLI round trip), CI on GitHub | not run yet | IMPLEMENTED |

## Required test categories

| Category | Where |
|---|---|
| Callsign encoding/decoding | test_core (addresses, all categories); conformance layer 1 |
| Frame parsing | test_core; conformance layers 2–4 |
| FEC and integrity | test_core (Golay all patterns, Viterbi with error injection, CRC) |
| Packet reconstruction | test_core; test_pipeline (SMS UTF-8, truncated transmission) |
| Codec 2 audio | test_pipeline `test_voice_bits_exact_over_iq` (3200, 1600) |
| KISS framing and escaping | test_kiss (C), test_kiss.py |
| Truncated serial frames, malformed input | test_kiss fuzz: random bytes, bad escapes, overflow |
| Noise and frequency offset | test_pipeline AWGN, ±3 kHz, clock ppm; sweep |
| Sync loss and recovery | test_pipeline `test_sync_loss_and_reacquire` |
| Queue saturation | test_kiss.py (`test_sim_queue_saturation_is_bounded`, `test_client_rx_queue_bounded`); test_tnc (modem queue full → frame dropped and counted) |
| UI navigation | test_ui_mock |
| Resource usage | firmware/profiles.md (flash, RAM, stack); decoder CPU (below) |
| Firmware build reproducibility | pinned SHAs + toolchain digest; `build_profiles.sh` |
| Safe initialization and shutdown | test_tnc (disarmed at power-up, arm pending until confirmed, underrun stop, maximum duration, disarm aborts the stream, RX-only profile refuses arming); test_kiss.py (`test_sim_defaults_to_no_tx`, `test_sim_underrun_sends_empty_frame`, `test_sim_max_tx_duration`, `test_sim_violation_terminates_stream_and_disarm_aborts`) |

## Performance (measured on the host)
- **Decoder CPU, 60.5 s BERT stream, `m17link decode`, one thread:**

  | Input | CPU time | Speed |
  |---|---|---|
  | baseband 48 kHz | 0.25 s | 243× real time |
  | IQ 48 kS/s | 0.41 s | 148× |
  | IQ 240 kS/s | 0.88 s | 68× |
  | IQ 1.92 MS/s | 3.2 s | 19× |

  Peak RSS is 14 MB.
- **Processing latency:** one frame (40 ms) plus filter delay. Not measured end to end on hardware.
- **Queue overruns:** counted everywhere. None occurred in the tests, except where a test provokes them on purpose.

## Soak, fuzz and long runs *(Phase 3; SIMULATION, not hardware)*
Evidence: [soak_phase3.json](evidence/soak_phase3.json), [ui_responsiveness_phase3.json](evidence/ui_responsiveness_phase3.json).

| Phase | What ran | Result |
|---|---|---|
| apl | 24 simulated air hours of the application-layer protocol over a 4800 bit/s simulated bearer (5 % loss, 2 % duplicates, 2 % corruption, 0.12 s per-packet overhead), 80 % confirmed / 20 % unconfirmed messages of 0–20,000 B, one reconnect per hour | 12,360 sent; 9,842 delivered and confirmed; 2,518 sent unconfirmed (by design, no ACK); **0 failed, 0 content mismatches, 0 acked-but-not-delivered**; nothing left in reassembly at the end; Python heap flat (6.0–7.0 MB each hour); RSS 45 → 57.5 MB in the first 4 h, then flat |
| goodput | same run | packet goodput 4,238 bit/s; application goodput 3,163 bit/s (after headers, ACKs, retries and repeats). Simulated, not on air |
| saturate | 200 sends into a 4-message queue | 4 accepted, 196 refused with "queue full", the endpoint works afterwards |
| fuzz | 200,000 random APL packets, 200,000 random IPv4 datagrams, 20,000 random KISS byte strings, 600 s of pure noise into the decoder | 0 exceptions; bounded partial state; noise: 33 false syncs, **0 trusted stream frames, 0 CRC-good packets** |
| iq | 60 min of synthetic FM IQ (48 kS/s, noise), streamed through the decoder | 1,666 / 1,666 packets; 69× real time; RSS 59 → 65 MB |
| voice | 600 s voice stream, 15,000 frames | 0 frame-number gaps, all trusted, payload identical; host Codec 2 3200 decode 0.053 ms per 40 ms frame |
| modes | packet → data stream → voice 3200 → voice+data 1600 → packet → data stream | each classified correctly |

Stream modes carry no packet CRC: their goodput is not comparable with packet mode, and the soak's data integrity
checks run on the application layer's own CRC-32.

A bug found by the soak and fixed: the APL sender ignored an UNKNOWN acknowledgement with count 0 (all fragments
lost), so such a message only failed after its retries. It now resends in full
(`tests/sdk/test_apl.py::test_all_fragments_lost_then_unknown_triggers_resend`, which fails without the fix).

## Simulation results (synthetic, see SDR_DECODER.md)
- **PER, 100-byte packets:** 1.0 at 6 dB CNR, 0.25 at 8 dB, 0 at 10 dB and above.
- **Frequency offset:** −3 … +3 kHz at 20 dB CNR, every packet OK.
- **BERT after FEC:** 8.7e-3 at 6 dB; 0 errors in 39,176 bits at 8 dB.
- **Wrong "trusted" stream payloads (data streams, Phase 2 gate):** over the CNR 5–8 dB sweep 14 in total (was 270);
  at 6 dB 0 (was 83). Details in [VOICE_QUALITY.md](VOICE_QUALITY.md).
- **Goodput:** [THROUGHPUT.md](THROUGHPUT.md) (simulated).
- **Conventional regression:** [REGRESSION.md](REGRESSION.md).

## Phase 4 results (host and CI; not hardware)

| Test | Result |
|---|---|
| RadioFoundry host suite with overlays 0001–0003 (`make -C tests/host run`) | rc 0, 123 programs PASSED, including `debuglinkChipRegRxOnlyTest` (12 checks: every write form refused in RX-only builds) |
| `make stack-check`, daily-rx-only and daily-rx-only-novoice | every task fits; least free idle task 120 B |
| Preflight (`tests/tools`, 17 tests) | each wrong image, flag set, calibration layout, changed backup, generic stock file, unapproved ID stage, report path in the backup folder and read-back mismatch gives NO-GO |
| Release preflight `--release-only` on the built release | GO (release files only) |
| IQ front end at 2.016, 2.4 and 6 MS/s with a neighbour 25 kHz away, 40 dB stronger | packet decoded, neighbour rejected; before the two-stage decimator, 6 MS/s failed with the neighbour 20 dB up |
| Same under ASan/UBSan | clean |
| ctest (5), pytest integration/sdk/tools/simulation (185) | all pass |
| Windows package on a GitHub `windows-2022` runner | see the CI run; `evidence/selftest_report.json` in the release |

## Phase 5B results: RX+TX profiles (host and build; not hardware)

| Test | Result |
|---|---|
| RadioFoundry host suite with overlays 0001–0004 (`make -C tests/host run`) | rc 0, including `m17linkTxGuardTest` (36 checks, 0 failed) and `run-ui` with the guard on (11,975 screens, 0 problems; four new Remote TX scripts) |
| `build_profiles.sh m17link-daily m17link-experimental` | both build; real `tx()`, guard linked, no RAM stub, KISS linked |
| `make stack-check`, m17link-daily and m17link-experimental | every task fits; least free idle task 120 B (as upstream) |
| Overlay 0004 against the other profiles | `daily-rx-only-novoice` and `daily` byte-identical with and without it (same commit time) |
| RadioFoundry host suite with overlays 0001–0005 | rc 0; `m17VoiceC1600Test` 1,711 checks (1600 RX queue and halves, TX pairs, drop of a whole pair, release, codec switch), `m17VoiceTest` 248, `m17VoiceTxTest` 1,564; `run-ui` 11,975 screens, 0 problems, with the new codec-row script |
| `research/codec2` `test_c2x1600` (and the ASan/UBSan build) | PASS; check 7 golden digest `f9a0285d` over 300 frames unchanged by the half-frame split; check 8 halves equal whole frames with the scratch overwritten between halves |
| `build_profiles.sh` with overlay 0005 | m17link-experimental 640,176 B / 179,600 B, 1600 symbols linked; `m17link-daily`, `daily-rx-only-novoice`, `daily` byte-identical with and without 0005; stack check: every task fits, least free idle task 120 B |
| Phase 5B optimisation: `test_c2x1600` (and ASan/UBSan) | PASS; golden digest now `98eb96fd` (envelope change: 81.1 dB SNR against the previous output, ≤ 4 LSB); new check 9: paired envelope against c2fx's on 20,000 random sub-frames (harmonic counts equal, amplitude ≤ 7 Q11, spectrum ≤ 131) |
| Phase 5B quality (`quality.py`) | 1600 ref→fx STOI 0.8224 (min 0.7489), mel 7.08 dB; fx→fx 0.8267; decoder mel vs reference 1.617 dB: unchanged |
| ARM proxy profile (`arm_profile.sh`, 11 s of speech) | 1600 decode per 20 ms half 787,284 → 689,522 average, 822,632 → 724,572 peak instructions. An emulator count, not C-SKY time |
| Pitch (`pitch_test.py --gate`) | PASS; c2x1600 vs reference gross/octave: clean 3.1/0.3 % vs 2.4/0.3 %, noisy 11.7/2.6 % vs 11.4/2.9 %, phone 5.5/2.9 % vs 6.2/2.9 % |
| C-SKY research builds | full 1600 codec `-O2` text 38,858 B; stack `c2x1600_decode_half` 776 B, `c2x1600_encode_half` 1,036 B |
| Overlay 0005 with diagnostics and the 1600 bench stage | host suite rc 0; `m17VoiceC1600Test` 1,716 checks (timing average, peak, a 21 ms half counted late); `m17BenchC1600Test` (40 decode and 40 encode halves of the real codec, a yield after each, encodes with the scheduler held, first-half CRC `df13a4ab`); `m17BenchTest`, `m17BenchEncoderTest` unchanged; `rfoundry_debug.py --self-test` reads the new keys; `run-ui` 11,975 screens, 0 problems |
| `build_profiles.sh`, final | m17link-experimental 644,976 B (71.57 %) / 179,640 B (84.95 %), 1600 symbols linked; m17link-daily 594,432 / 173,256, `daily-rx-only-novoice` 546,044 / 164,800, `daily` 594,216 / 173,128 (sizes unchanged by 0005); stack check: every task fits, audio 1,620 B free, idle 120 B |
| Preflight `--rxtx` (`tests/tools`, 26 tests in all) | correct RX+TX image passes; guard off, stub entry on, RX-only flags, stub `tx`, missing guard symbol and RAM stub each FAIL; c2fx gives the local-build licence WARN |

## Not tested (needs hardware or the operator)
- anything on the DM-32UV
- RSP1B or PLUTO captures
- OnAir load in the real application (4.3.0)
- Windows execution
- Raspberry Pi 5 (only qemu-emulated)
- the SoapySDR adapter against real devices
- on-air goodput, audio continuity on a real link

## Failures
None in the final runs.

Problems found and fixed during development (details in the git history):
- a UBSan report on `memcpy` with NULL when the length is 0
- a spectrum scaling bug in Studio
- the plugin exporting core symbols
- a 1600 Codec 2 non-determinism, worked around by comparing bits
- the trusted-frame gate made stricter after AWGN sweeps
- the data-stream trust limit lost after a resync (Phase 2)
- the CLI starting a new call on every resync, and the OnAir plugin never playing audio (Phase 2)
- the firmware Tools menu losing the zone-offer shortcut when the host link entry was added (caught by uiFlowTest)
- the APL sender ignoring an UNKNOWN acknowledgement with count 0 (Phase 3, caught by the soak)
- Studio's SDR research tab passing an absolute frequency where a tuning offset was meant (Phase 3)
