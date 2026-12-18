<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 4 (DATA ONLY and bidirectional voice)

Template: [PARALLEL_SESSIONS.md](../development/PARALLEL_SESSIONS.md). Hebrew report: [REPORT_HE.md](REPORT_HE.md).

- **Branch and last commit:** `feature/data-only-voice` (from `origin/develop` f1b05a6); pull request to `develop`, not merged.
- **Product decision recorded here (RC2): NO STORED VOICE ON THE DM32.** No persistent voice storage, voice inbox or
  history, stored playback, recording files, external-flash allocation for voice, or full-recording buffers. Voice is
  streamed through bounded buffers; persistent voice, playback history and audio files belong to the Raspberry Pi
  Gateway and Telegram. Text messaging (Hebrew included) and live M17 voice are unchanged. The Phase 14 / 18B / 22A
  stored-voice studies are no longer RC2 requirements (banner added to `docs/architecture/VOICE_MESSAGES.md`; rows M06/S05
  proposed superseded). Nothing was deleted.
- **Owns (edited):** `datavoice/`, `tests/datavoice/`, `docs/data-only-voice/`.
- **Done:**
  - HOST_VERIFIED: streaming Codec 2 3200/1600 <-> M17 payloads; bounded playout; Telegram <-> M17 conversion with
    limits (30 s configurable), normalisation, clipping/silence/length checks; bounded C application layer on the
    existing APL and DATA ONLY wire, interoperating with the Python APL; router, `0xA1` envelope, transfer screen model,
    reliability contract and an `AplReliability` adapter; 132 tests.
  - SIMULATION_VERIFIED: voice paths A-F (including synthetic IQ, golden vectors bit-exact, radio fixed-point decoder),
    DATA ONLY throughput with the C code in the loop.
  - Pi validation package (`datavoice/pi/`), Hebrew instructions and checklists.
- **Not done / blocked:** every hardware claim (DM32 voice to/from the Gateway, Telegram conversion with a real bot);
  firmware integration of the C layer (C-SKY size/stack unmeasured); UI simulator screen; Gateway wiring (PR #23 open);
  Session 1's reliability policy; PI_VERIFIED (operator must run the package).
- **Tests run:** `python -m pytest -q tests/datavoice` (132 passed, ~20 s; needs libcodec2, ffmpeg, gcc, the built core).
  Also run before the first commit: `tests/sdk` (326 passed, 3 skipped) and `ctest` (17/17) by the audit.
  `python -m m17link_dv --out DIR` (full, ~11 s) and `bash datavoice/pi/run_pi_validation.sh --quick`.
- **Contracts changed:** none. APL v1, VD v1, DATA ONLY datagram, KISS, `m17link.location.v1` untouched.
  Proposed (not applied): `0xA1` application envelope `m17link.app.v1`, `ReliabilityPort`.
- **Integration requests:** IR-S4-1..5 in [INTEGRATION_REQUESTS.md](../development/INTEGRATION_REQUESTS.md);
  details in [INTEGRATION_CONTRACT.md](INTEGRATION_CONTRACT.md).
- **Hot files touched:** `STATUS.md` (one section), `docs/INDEX.md` (one row), `docs/development/INTEGRATION_REQUESTS.md`
  (appended section), `docs/architecture/VOICE_MESSAGES.md` (banner). No firmware, gateway, sdr, CI or ROADMAP change.
- **Hardware checks needed:** [HARDWARE_CHECKLIST_HE.md](HARDWARE_CHECKLIST_HE.md) H1-H8; Pi run
  ([PI_INSTALL_HE.md](PI_INSTALL_HE.md)); a real DM32 voice IQ recording for Session 3.
- **Next step:** (1) the operator runs the Pi package; (2) Session 2 wires `bridge.to_radio/to_telegram`; (3) Session 1
  decides the reliability policy; (4) the firmware session integrates `m17l_aplmin` behind a switch and measures it;
  (5) physical checklist.

## Findings worth knowing before building on this
- **DATA ONLY is not a throughput feature.** In the model and in the C-driven simulation the packet bearer beats the
  stream bearer from 400 B up at 0-5 % frame loss. 3200 bit/s is gross capacity; ~1.4 kbit/s useful for 1 KB at 2 % loss.
  Standalone messaging on the handheld should therefore be packet + APL first; DATA ONLY stream TX is optional.
- Packet-level short text and GPS reports must stay on SMS/VD packets (the router enforces this).
- Voice delivery has no "played" level and is never auto-resent.
- libcodec2's decoder is non-deterministic across instances; compare encoded bytes for exactness.
