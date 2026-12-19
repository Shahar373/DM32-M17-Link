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

## Finding recorded by these tests (SYNTHETIC, not fixed here)

A **steady non-M17 carrier longer than about 1 s** (here 1.5 s) is adopted by the AFC as background
(`afc_background_adopted`). After it ends the detector flickers ENERGY_DETECTED/OTHER_ACTIVITY for several seconds
(≈10 % of segments energetic although the input is stationary noise again). This errs on the busy side (delayed
transmissions, never a collision), so it is safe for LBT, but it would show as unexplained busy time in the field. A
carrier of 0.5 s clears within about 1 s. Candidate follow-up: re-learn the AFC background when the adopted carrier
disappears. Characterised by `test_long_steady_carrier_is_never_cleared_while_present_and_errs_on_the_busy_side`.
