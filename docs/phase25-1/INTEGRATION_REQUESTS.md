# Phase 25.1: integration requests

## Requests from Phases 18B, 19B, 22B and 25A handled here

| Request | What it asked | Phase 25.1 outcome | Evidence |
|---|---|---|---|
| IR-18B-4 | messenger: adopt m17a@1.0 or keep the 19A records | **resolved** differently: one contract **m17a@1.1** shared by the 18B store and the 19B adapter | `research/storage/integration/m17a.h`, `test_contract_m17a` (HOST) |
| IR-18B-9 | link Phase 18B from the index and STATUS | **resolved** | `docs/INDEX.md`, `STATUS.md` |
| IR-18B-10 | hardware matrix row for persistent storage | **resolved** (row updated to m17a@1.1, still NOT VERIFIED) | `docs/release/HARDWARE_VALIDATION_MATRIX.md` |
| IR-19B-1 | raise the flow floor to 130 and run the C tests in CI | **resolved**: floor 133 (all current flows), `make -C tests/messenger-ui run` already in the job | `.github/workflows/ci.yml` job `messenger-ui` |
| IR-22B-3 | remove the 1600 decoder's start-up transient | **re-diagnosed**: the cause is the encoder's zero frame; superseded by IR-25.1-A1 | [AUDIO_REVIEW.md](AUDIO_REVIEW.md) §3 |
| IR-22B-6 | correct the 22A encoder-equality sentence | **resolved** | `docs/phase22a/CODEC_AUDIT.md` |
| IR-22B-7 | Phase 22B in the root documents | **resolved** | `STATUS.md`, `ROADMAP.md`, `docs/INDEX.md` |
| IR-25A-01 | accept the `HOME == 5 \|\| HOME == 6` guard in `m17link_ui.c` | **accepted** (merged with PR #11) | merge commit of PR #11 |
| IR-25A-03 | translation for "(status)" | **resolved** with the existing key `M17A_MI_T_STATUS`, no new key | `m17l_home_e3.c`, gallery |
| IR-25A-07 | accept the uiSim tokens `rssi:` `rxsleep:` `airam:` `chname:` | **accepted** (overlay 1100 merged) | overlay 1100 |

Not acted on, by instruction: IR-22B-2 (limiter 28000 → 16000: reproduced, production limiter unchanged),
IR-22B-1 (Audio Test menu in firmware), IR-25A-06 (E.3 as a profile default), IR-18B-2 (application flash area).

## New requests

| ID | Owner | Request | Why | Verification |
|---|---|---|---|---|
| IR-25.1-S1 | Storage owner | Handle the sequence-number wrap: saturate and switch the store to read-only (or force a compaction that renumbers) before `0xFFFFFFFF` | KI-25.1-7 | HOST test from `seqwrap.c`, SIMULATION |
| IR-25.1-S2 | Messenger + storage owners | Route the adapter's message and conversation writes through `m17a_*` so there is one writer | KI-25.1-8 | HOST (`test_phase19b_store`, `tests/storage`) |
| IR-25.1-S3 | Storage owner | If a 1.0 store can exist on a radio before 1.1 ships: a one-time migration that moves station conversations at ids 1/2 above 16 | KI-25.1-9 | HOST test with a 1.0 image |
| IR-25.1-A1 | c2x1600 / codec owner | Emit a valid silence frame (uniform LSPs, lowest energy) instead of an all-zero first frame; update the 1600 golden vectors; then check whether the radio transmits the first frame (SDR capture) | KI-25.1-10 | HOST, then hardware plan C-3 |
| IR-25.1-H1 | E.3 / UI owner | Decide what "Last heard" means (rename to "Last report" or feed it from voice and text) before E.3 or E becomes a default | KI-25.1-1 | SIMULATION, then hardware plan A-4 |
| IR-25.1-H2 | E.3 / UI owner | RTL alignment of the VFO name row, translated "TX" label, ellipsis on long names | KI-25.1-2, KI-25.1-3 | SIMULATION |
| IR-25.1-M1 | Messenger owner | Space between text and sender label in Hebrew Everyone rows; ellipsis side in RTL search | KI-25.1-4, KI-25.1-5 | SIMULATION |
| IR-25.1-C1 | Owner | Choose the profile for Lean + E.3 + V2 (config D) if it is wanted on a radio, after hardware plan group A | D is within every budget ([MEMORY_REPORT.md](MEMORY_REPORT.md)) | owner decision, then HARDWARE |
