# Review of the SDR-owned integration requests from PR #39 (data-only voice)

Reviewed on the SDR side only (IR-S4-1 to IR-S4-5, then IR-S4-8 after PR #39 merged); the PR's branch (`feature/data-only-voice`) was not edited. Statuses are the SDR
session's view. Evidence label for everything here: HOST/SYNTHETIC (no hardware).

| ID | Owner | Request | SDR status |
|---|---|---|---|
| IR-S4-1 | Gateway | call bridge (`bridge.to_radio` / `to_telegram`) | not SDR-owned. SDR side offers `VoiceAssembler` events and `VoiceStream.frames`. |
| IR-S4-2 | reliable messaging | own `ReliabilityPort` policy | not SDR-owned. The SDR air-path contract for ACK/retry/duplicates is exercised by `sdr/tests/offline_integration/test_reliable_messaging.py` (reference double). |
| IR-S4-3 | firmware | `aplmin` layer | not SDR-owned. |
| **IR-S4-4** | **SDR** | **add a real DM32 voice recording to the IQ recording requirements; keep `VoiceStream.frames` public** | **DONE (documentation + test)**: V3/V4 and the "Real DM32 voice recording" section in `DM32_IQ_RECORDING_REQUIREMENTS.md`; `test_voice_stream_frames_attribute_stays_public` pins the attribute name, type and content. The recording itself is NOT DONE (needs the DM32; hardware not available this round). |
| IR-S4-5 | owner | Pi validation | blocked by hardware (Pluto USB connector damaged); covered by the consolidated checklist `HARDWARE_VALIDATION_CHECKLIST.md`. |

| **IR-S4-8** | **SDR** | confirm the second call is not lost after a zero-valued gap with the passband floor estimator | **CONFIRMED AND FIXED** (not a documented limitation any more): see `NOISE_FLOOR_ESTIMATOR.md` §6. `tests/datavoice/test_e2e.py::test_noiseless_gap_is_a_documented_limitation_of_the_floor_estimator` still passes (it only demands 25 frames in the first stream and 0, 17 or 25 in the others); with this change the second call is 25/25 for every gap, and that docstring and `KNOWN_ISSUES` item 17 can be updated by their owner. |

Compatibility notes for the bridge authors: `VoiceStream.frames` maps frame index to a 16-byte payload (trusted frames
only; doubtful ones are in `untrusted`); `codec_bytes(conceal)` returns the byte string plus a per-frame fill map; a
stream shorter than ~3 frames is not delivered by the receiver (too little to detect).
