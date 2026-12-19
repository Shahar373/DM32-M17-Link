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
    reliability contract and an `AplReliability` adapter; the end-to-end chains, the impairment matrix and the reliable-messaging model.
  - SIMULATION_VERIFIED: the real Gateway adapter (`VoiceService`, `M17Modulator`/`M17Demodulator`) over synthetic IQ with CFO, burst loss
    and half-duplex turnaround; the VD-ack model against the PR #40 contract; voice paths A-F (including synthetic IQ, golden vectors bit-exact, radio fixed-point decoder),
    DATA ONLY throughput with the C code in the loop.
  - Pi validation package (`datavoice/pi/`), Hebrew instructions and checklists.
- **Not done / blocked:** every hardware claim (DM32 voice to/from the Gateway, Telegram conversion with a real bot);
  firmware integration of the C layer (compiled for C-SKY, not linked: see below); UI simulator screen; the Gateway fixes G-1/G-2
  and its acknowledgement roles (their tree; PR #23 open); PI_VERIFIED (operator must run the package).
- **Tests run:** `python -m pytest -q tests/datavoice` (152 pass + 9 Gateway-integration and 2 firmware-contract tests that need
  `DV_GATEWAY_TREE` / `DV_FIRMWARE_TREE` and are skipped without them; ~20 s; needs libcodec2, ffmpeg, gcc, the built core). CI:
  `.github/workflows/datavoice-ci.yml` (new file; `ci.yml` untouched).
  Also run before the first commit: `tests/sdk` (326 passed, 3 skipped) and `ctest` (17/17) by the audit.
  `python -m m17link_dv --out DIR` (full, ~11 s) and `bash datavoice/pi/run_pi_validation.sh --quick`.
- **Contracts changed:** none. APL v1, VD v1, DATA ONLY datagram, KISS, `m17link.location.v1` untouched.
  Proposed (not applied): `0xA1` application envelope `m17link.app.v1`, `ReliabilityPort`.
- **Integration requests:** IR-S4-1..8 in [INTEGRATION_REQUESTS.md](../development/INTEGRATION_REQUESTS.md);
  details in [INTEGRATION_CONTRACT.md](INTEGRATION_CONTRACT.md).
- **Hot files touched:** `STATUS.md` (one section), `docs/INDEX.md` (one row), `docs/development/INTEGRATION_REQUESTS.md`
  (appended section), `docs/architecture/VOICE_MESSAGES.md` (banner). New `.github/workflows/datavoice-ci.yml` (`ci.yml` itself untouched). No firmware, gateway, sdr or ROADMAP change; patches for other sessions' files are *files here* (`patches/`), never applied.
- **Hardware checks needed:** [HARDWARE_CHECKLIST_HE.md](HARDWARE_CHECKLIST_HE.md) H1-H8; Pi run
  ([PI_INSTALL_HE.md](PI_INSTALL_HE.md)); a real DM32 voice IQ recording for Session 3.
- **Next step:** (1) the operator runs the Pi package; (2) Session 2 wires `bridge.to_radio/to_telegram`; (3) Session 1
  decides the reliability policy; (4) the firmware session integrates `m17l_aplmin` behind a switch and measures it;
  (5) physical checklist.

## What remains for firmware integration (exactly)
Done by this PR: a bounded C99 module (`datavoice/c/m17l_aplmin.[ch]`, no malloc, no globals, single reassembly slot, <= 64 fragments),
interoperating with the Python APL and the DATA ONLY datagram framing, host-tested with the C code in the loop; compiled for the
firmware CPU (`csky-elf-gcc` 14.2.0, `-mcpu=ck803s -Os`): 2.4 KB code, 88 B stack, 2.3 KB RAM at a 1 KB message slot.
Remaining, **all firmware-session work** (`firmware/` was not touched; IR-S4-3):
1. Copy/overlay the module into `firmware/apps/` behind a new switch (e.g. `CONFIG_M17LINK_DATAONLY`, default off, in no shipped profile).
2. Call it from the host-interface packet path for APL kinds; supply a clock (`aplm_*_expire`) and the single TX path
   (the same packet slot, TX gate and listen-before-talk as PR #40; **no second ack/retry layer**: VD text stays PR #40's, APL owns transfers).
3. Decide the message-slot size (`APLM_MAX_MSG`: 256 B = 788 B RAM ... 2048 B = 4.4 KB RAM) against the RAM headroom of `m17link-preview-next`
   (176,032 B used) and the stack margins (UI 640 B): re-run the stack gate and `m17_stack`; add the profile's floors.
4. UI: the transfer screen model is `dataonly/standalone.py` (EN/HE strings, one transfer each way, cancel); a simulator screen first.
5. RF checks (operator only): `HARDWARE_CHECKLIST_HE.md`. Nothing here transmits.
Not part of this work and not to be built: any stored voice, voice inbox/history or recording buffer on the handheld.

## Findings worth knowing before building on this
- **DATA ONLY is not a throughput feature.** In the model and in the C-driven simulation the packet bearer beats the
  stream bearer from 400 B up at 0-5 % frame loss. 3200 bit/s is gross capacity; ~1.4 kbit/s useful for 1 KB at 2 % loss.
  Standalone messaging on the handheld should therefore be packet + APL first; DATA ONLY stream TX is optional.
- Packet-level short text and GPS reports must stay on SMS/VD packets (the router enforces this).
- Voice delivery has no "played" level and is never auto-resent.
- libcodec2's decoder is non-deterministic across instances; compare encoded bytes for exactness.
