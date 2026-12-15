<!-- SPDX-License-Identifier: MIT -->
# Phase 22A integration requests

Phase 22A wrote only in its own directories. These are requests to the owners of other areas; none has been
implemented. Each needs the owner's decision.

| ID | To | Request | Why | Evidence |
|---|---|---|---|---|
| IR-22A-1 | Shared root docs (STATUS.md, docs/INDEX.md, ROADMAP.md) | Add Phase 22A: link `docs/phase22a/`, the lab (`tools/audio-lab/`) and the gallery. STATUS line: "22A offline audio lab: HOST_VERIFIED (133 tests, selftest 13/13); radio NOT VERIFIED". | Root docs are read-only in this phase. | TEST_RESULTS.md |
| IR-22A-2 | Firmware (future session) | On-radio "codec self-listen" diagnostic mode, no TX: design in [LOOPBACK.md](LOOPBACK.md) §"Future on-radio local diagnostic mode". | Lets the owner judge mic level and codec sound on the real radio without transmitting. | Design only |
| IR-22A-3 | Firmware audio (future session) | Evaluate a look-ahead/soft limiter before the encoder so codec input stays below full scale; keep the upstream HPF/limiter; no spectral NR, no gate. | Fixed-point decoder saturates on hot input (KI-22A-7). | AUDIO_PROCESSING.md, HOST |
| IR-22A-4 | Phase 18 storage session | Consider the voice-message record format and interface in [STORAGE_INTERFACE.md](STORAGE_INTERFACE.md); the lab can supply frame streams for a host model. | Messages > 15 s or persistent messages need flash. | VOICE_RECORDING_FEASIBILITY.md |
| IR-22A-5 | CI owners | Optionally add a job: `python -m pytest -q tests/audio-lab` (needs `numpy`, `pycodec2==4.1.1`; UI test skips without Node/Playwright) and `tools/audio-lab/build_native.sh` for the radio-fx backend. | CI workflows are read-only in this phase. | TEST_RESULTS.md |
| IR-22A-6 | Codec licence track | The c2fx 3200 table licence question (codec2 issue 81) still blocks redistribution of a radio-fx binary; the lab builds it locally only. | Licensing. | CODEC_AUDIT §7 |
| IR-22A-7 | Upstream Codec 2 (optional, owner's choice) | Report that `codec2_rand()` state is process-global, so decoders interfere. | Repeatability for tools; not a radio issue. | KI-22A-1 |
| IR-22A-8 | Messaging UI session | If voice messages get a UI, show duration and size using the table in VOICE_RECORDING_FEASIBILITY §1. | Consistency. | – |
