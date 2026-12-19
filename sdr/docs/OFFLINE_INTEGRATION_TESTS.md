# Offline integration tests (no hardware, no RF)

Location: `sdr/tests/offline_integration/`. Run: `PYTHONPATH=sdr:host/sdk/python:gateway python -m pytest -q sdr/tests/offline_integration`
(with `M17LINK_LIB` pointing at the built native library). Evidence label: **SIMULATION / SYNTHETIC / HOST**. None of
this is a hardware result.

| File | What is real | What is a stand-in | Proves |
|---|---|---|---|
| `test_voice_chain.py` | Gateway `VoiceService` (encode, container pack/unpack, decode), SDK Codec 2, SDR stream synthesiser, ModemReceiver, VoiceAssembler | minimal `core` namespace (only `cfg.gateway.data_dir`), SYNTHETIC channel | Gateway voice blob is bit-exact through the modem at CNR 30 dB (3200 and 1600); corrupted container rejected; at CNR 4 dB no corrupted frame is trusted; `VoiceStream.frames` is public (IR-S4-4). Skipped if the gateway package or libcodec2 is missing. |
| `test_halfduplex_scheduling.py` | `HalfDuplexController`, `PlutoRadio` over the fake IIO device, ModemReceiver, ActivityDetector, receiver-filtered synthetic noise | `LbtScheduler` in `refmodel.py` (reference listen-before-talk gate) | TX waits for an occupied channel plus hang, never transmits while busy or UNKNOWN (filter-edge channel, gain change), own TX is followed by RX recovery to IDLE with reliable floor and no floor reset. |
| `test_reliable_messaging.py` | see the matrix below | reference policy | the SDR air path under an ACK/retry loop; real ReliabilityPort is tested in `test_reliability_port_real.py` |

The policy owners are the Gateway session (scheduling, TX inhibition on an unknown channel) and the reliable-messaging
session (retry, TTL, ACK). The doubles encode the selected architecture only so the SDR surfaces can be exercised;
replace them with the real modules when they are importable. Never claim these as proof of the real Gateway.

## Real implementation vs reference double vs SDK fallback (read this first)

Every test name says which it is. `test_real_*` use merged production code unmodified; `test_double_*` use a reference
double defined in this folder (`refmodel.py` or the test file); there is **no silent SDK fallback**: if a real module cannot
be imported the test is skipped, and the skip is visible with `pytest -rs`.

| Test group | Kind | Production code exercised | Double / stand-in |
|---|---|---|---|
| `test_voice_chain.py::test_real_*` | REAL | Gateway `VoiceService` (develop), SDK Codec 2 and VMSG container, SDR modem, `VoiceAssembler` | `core` namespace (`cfg.gateway.data_dir` only), no transfers/DB |
| `test_reliability_port_real.py::test_real_*` | REAL | **merged PR #39** `m17link_dv.dataonly.reliability.AplReliability` over SDK `apl.Endpoint` + `SimBearer` | the simulated lossy channel (SYNTHETIC); this is the APL scheme, **not** the VD type-6 scheme |
| `test_halfduplex_scheduling.py::test_double_lbt_*` | REAL transport + DOUBLE policy | `HalfDuplexController`, `PlutoRadio` (fake IIO), `ModemReceiver`, `ActivityDetector` | `LbtScheduler` (the Gateway's real scheduler is not part of the SDR tree) |
| `test_reliable_messaging.py::test_double_*` | REAL air path + DOUBLE policy | testsig packets, channel, `ModemReceiver` | ACK/retry/dup policy in the test (VD type-6 style); real counterpart is PR #40 firmware/Gateway code (not on develop) |

## Finding recorded by these tests (SYNTHETIC): FIXED in the follow-up branch

A **steady non-M17 carrier longer than about 1 s** (here 1.5 s) is adopted by the AFC as background
(`afc_background_adopted`). After it ends the detector flickers ENERGY_DETECTED/OTHER_ACTIVITY for several seconds
(≈10 % of segments energetic although the input is stationary noise again). This errs on the busy side (delayed
transmissions, never a collision), so it is safe for LBT, but it would show as unexplained busy time in the field. A
carrier of 0.5 s clears within about 1 s. Candidate follow-up: re-learn the AFC background when the adopted carrier
disappears. Characterised by `test_long_steady_carrier_is_never_cleared_while_present_and_errs_on_the_busy_side`.

**Update:** the finding above is fixed (smoothed adopted background) and its regression tests are in `sdr/tests/test_gap_and_carrier.py`;
see [NOISE_FLOOR_ESTIMATOR.md](NOISE_FLOOR_ESTIMATOR.md) §6. The real-Gateway round trip is in `test_gateway_vgw_real.py`
(REAL Gateway code from a read-only checkout of PR #23 through `M17LINK_VGW_DIR`; skipped without it).

## Paired comparison: receiver before and after this change (SYNTHETIC, HOST x86_64)

Same code base, same seeds; "old" = the modem of PR #43 (merged develop), "new" = this branch. Logs in
`sdr/results/paired_before_after/`. Sweeps `cnr` (22 points x 30), `cfo_cnr8` (18 x 30), `dropout_in_payload` (12 x 15), `corpus`
(30 x 10), then `m17link_sdr.compare --gate`.

| Item | Old | New |
|---|---|---|
| wrong payloads (false accepts), all four sweeps | 0 | 0 |
| every non-timing column of all 1680 trials (decoded, missed, duplicates, CRC and LSF failures, sync time, decode latency) | reference | identical in every trial (checked row by row; only `proc_s` differs) |
| compare gate | PASS | PASS |
| missed frames in the sweeps | reference | no change; the only effect is the gap and carrier cases above |
| zero-gap second call | 17 to 24 of 25 frames or lost | 25 of 25 |
| false IDLE during a non-M17 carrier | 0 | 0 |
| BUSY more than 1 s after a 1.5 to 5 s carrier | 90 to 100 % | 0 % |
| CPU, 1 MS/s modem, 10 s synthetic | 9.1 % of one core, block p95 6.3 ms | 10.0 %, p95 7.3 ms |
| summed `proc_s` of the 1680 sweep trials | 48.3 s | 51.3 s (+6 %; per sweep -1.5 %, +14.6 %, +4.9 %, +10.5 %) |
| CPU, 250 kS/s modem | 5.6 %, p95 4.2 ms | 5.6 %, p95 4.0 ms |

Latency and CPU: the added work is one comparison per segment and a 9-bin boxcar when the AFC adopts a background, which is
negligible by construction. The 1 MS/s difference (9.1 to 10.0 %) and the +6 % in `proc_s` are in the range of run-to-run noise (the same sweep type moves from -1.5 % to +14.6 %): the two benchmarks were run one
after the other on a shared CI-class container while other jobs were active (the baseline column moved similarly). It is **not** a
measured regression and not a clean measurement either; the Raspberry Pi 5 figure is still the PL-bench result of PR #35.
Decode latency (frame to event) is unchanged: no buffering was added. HARDWARE: none.

## Extended regression and the composite gate (this round)

`sdr/tests/test_extended_regression.py` (SYNTHETIC IQ, HOST): successive voice calls over noise and digital-zero gaps (0.05 to 1.0 s),
text/voice/text with digital silence, gain steps of -12/-6/+6/+12 dB between calls and +6 dB inside a call, a 2 s carrier before and
after a call, an interrupted call, receiver restart between and inside calls, `discontinuity()` mid-call, block sizes from 1000 samples
to a whole file, and synthetic vehicle fading (Rayleigh/Rician, 5 to 60 Hz Doppler, CNR 25 dB). Findings fixed: a corrupted frame
number could inflate the loss count; blocks of seconds lost frames. Characterised, not fixed (no per-frame CRC in M17 voice): one
`ok` voice frame with 5 wrong bits in 1995 at Rayleigh 5 Hz. `M17LINK_REQUIRE_REAL=1` makes real-implementation tests unskippable (see
[RELIABLE_MESSAGING_INTERFACE.md](RELIABLE_MESSAGING_INTERFACE.md)).
