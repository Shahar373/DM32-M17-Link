<!-- SPDX-License-Identifier: MIT -->
# Session 1 (Phase 18A): external flash research and host-side persistent storage

- Branch: `claude/eager-fermat-viiazy` (the environment allows only this `claude/*` branch; the brief's
  `feature/persistent-storage-research` is not permitted here), from `develop` @ `237bc1c`
  ("Merge Phase 17A AES research (PR #6) into develop").
- Verified merged into `develop` before starting: PR #5 (Phase 16.1, merge `e417448`), PR #4 (Phase 16.2, merge
  `ce90d3f`), PR #6 (Phase 17A, merge `237bc1c`).
- Goal: an evidence-backed external-flash ownership map, an offline backup analyzer, and a portable, host-tested
  persistent-storage library with simulator, stress tests and capacity model. No physical device is touched.
- Owns (may edit): `research/storage/`, `tests/storage/`, `docs/phase18a/`, `tools/storage-analysis/`.
- Reads only: everything else, including `firmware/`, `core/`, CI workflows, shared root documents, and the pinned
  RadioFoundry trees (fetched read-only to a scratch directory outside the repository).
- Shared contracts used: none changed. New format proposed: `M17P` container format 1 (research only).
- Will NOT do: flash, transmit, open a serial device, write SPI flash, change the RadioFoundry pin, force-push,
  edit production firmware or shared root documents, merge its own PR.
- Expected hot-file edits: none. CI wiring is an integration request ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md)).
- Parallel sessions: Session 2 (messaging UI), Session 3 (audio / Codec2). No shared files.
