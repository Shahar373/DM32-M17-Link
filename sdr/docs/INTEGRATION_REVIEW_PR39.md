# Review of the SDR-owned integration requests from PR #39 (data-only voice)

Reviewed on the SDR side only; the PR's branch (`feature/data-only-voice`) was not edited. Statuses are the SDR
session's view. Evidence label for everything here: HOST/SYNTHETIC (no hardware).

| ID | Owner | Request | SDR status |
|---|---|---|---|
| IR-S4-1 | Gateway | call bridge (`bridge.to_radio` / `to_telegram`) | not SDR-owned. SDR side offers `VoiceAssembler` events and `VoiceStream.frames`. |
| IR-S4-2 | reliable messaging | own `ReliabilityPort` policy | not SDR-owned. The SDR air-path contract for ACK/retry/duplicates is exercised by `sdr/tests/offline_integration/test_reliable_messaging.py` (reference double). |
| IR-S4-3 | firmware | `aplmin` layer | not SDR-owned. |
| **IR-S4-4** | **SDR** | **add a real DM32 voice recording to the IQ recording requirements; keep `VoiceStream.frames` public** | **DONE (documentation + test)**: V3/V4 and the "Real DM32 voice recording" section in `DM32_IQ_RECORDING_REQUIREMENTS.md`; `test_voice_stream_frames_attribute_stays_public` pins the attribute name, type and content. The recording itself is NOT DONE (needs the DM32; hardware not available this round). |
| IR-S4-5 | owner | Pi validation | blocked by hardware (Pluto USB connector damaged); covered by the consolidated checklist `HARDWARE_VALIDATION_CHECKLIST.md`. |

Compatibility notes for the bridge authors: `VoiceStream.frames` maps frame index to a 16-byte payload (trusted frames
only; doubtful ones are in `untrusted`); `codec_bytes(conceal)` returns the byte string plus a per-frame fill map; a
stream shorter than ~3 frames is not delivered by the receiver (too little to detect).
