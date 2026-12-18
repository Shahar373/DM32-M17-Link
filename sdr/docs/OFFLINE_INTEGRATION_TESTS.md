# Offline integration tests (no hardware, no RF)

Location: `sdr/tests/offline_integration/`. Run: `PYTHONPATH=sdr:host/sdk/python:gateway python -m pytest -q sdr/tests/offline_integration`
(with `M17LINK_LIB` pointing at the built native library). Evidence label: **SIMULATION / SYNTHETIC / HOST**. None of
this is a hardware result.

| File | What is real | What is a stand-in | Proves |
|---|---|---|---|
| `test_voice_chain.py` | Gateway `VoiceService` (encode, container pack/unpack, decode), SDK Codec 2, SDR stream synthesiser, ModemReceiver, VoiceAssembler | minimal `core` namespace (only `cfg.gateway.data_dir`), SYNTHETIC channel | Gateway voice blob is bit-exact through the modem at CNR 30 dB (3200 and 1600); corrupted container rejected; at CNR 4 dB no corrupted frame is trusted; `VoiceStream.frames` is public (IR-S4-4). Skipped if the gateway package or libcodec2 is missing. |
| `test_halfduplex_scheduling.py` | `HalfDuplexController`, `PlutoRadio` over the fake IIO device, ModemReceiver, ActivityDetector, receiver-filtered synthetic noise | `LbtScheduler` in `refmodel.py` (reference listen-before-talk gate) | TX waits for an occupied channel plus hang, never transmits while busy or UNKNOWN (filter-edge channel, gain change), own TX is followed by RX recovery to IDLE with reliable floor and no floor reset. |
| `test_reliable_messaging.py` | testsig M17 packets, channel, ModemReceiver | reference ACK/retry/duplicate policy (`refmodel.DuplicateWindow` and the test's `Link`) | A decoded packet carries exact text/src/dst, undecodable air yields no message, retries are bounded, a lost ACK gives a suppressed-and-re-ACKed duplicate, every TX waits for a free channel. `m17link_dv.dataonly.reliability` is tried via `importorskip` (PR #39 not on develop yet). |

The policy owners are the Gateway session (scheduling, TX inhibition on an unknown channel) and the reliable-messaging
session (retry, TTL, ACK). The doubles encode the selected architecture only so the SDR surfaces can be exercised;
replace them with the real modules when they are importable. Never claim these as proof of the real Gateway.

## Finding recorded by these tests (SYNTHETIC, not fixed here)

A **steady non-M17 carrier longer than about 1 s** (here 1.5 s) is adopted by the AFC as background
(`afc_background_adopted`). After it ends the detector flickers ENERGY_DETECTED/OTHER_ACTIVITY for several seconds
(≈10 % of segments energetic although the input is stationary noise again). This errs on the busy side (delayed
transmissions, never a collision), so it is safe for LBT, but it would show as unexplained busy time in the field. A
carrier of 0.5 s clears within about 1 s. Candidate follow-up: re-learn the AFC background when the adopted carrier
disappears. Characterised by `test_long_steady_carrier_is_never_cleared_while_present_and_errs_on_the_busy_side`.
