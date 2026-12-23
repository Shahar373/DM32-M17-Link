<!-- SPDX-License-Identifier: MIT -->
# Hand-off: FP3 resource study

- **Branch:** `claude/focused-gauss-t9loxu`, on top of FP2.1 (`144fffb`). No pull request, nothing merged.
- **Done (BUILD, HOST, SIMULATION):** four switches, off by default, and the profile `m17link-fp3-base`: 48,892 B flash and 5,832 B RAM less than FP2.1 with the
  same functions. Results, trade-offs and the recommended feature set: [RESOURCE_STUDY](../fp3/RESOURCE_STUDY.md).
- **Not done:** HD voice and HD DATA are measured together with the base, not integrated. The HD transmit path does not exist. CPU time is unknown. The RTOS
  heap was not reduced, because no low-water marks from a radio exist.
- **Tests:** listed in the study. All passed; skipped ones are counted there. Not run: gateway, Station Map, Home Station, SDR and Studio suites, whose code did not change.
- **Contracts changed:** none on the air or on the host link. With `HE_COMPACT`, Hebrew menu text in the debug link's `ui.toast` and `ui.banner` is not UTF-8.
- **Requests to others:** HD voice, HD DATA: build on `m17link-fp3-base`; take memory with `m17l_pool_claim()`, not static buffers; share one K=7 Viterbi decoder.
- **Hot files:** `firmware/scripts/build_profiles.sh`, `firmware/stack_floors.json`, `.github/workflows/ci.yml`, `firmware/profiles.md`, `STATUS.md`, `docs/INDEX.md`.
- **Hardware checks needed:** the four in the study, section "Needed on a radio before use".
- **Next step:** owner decides whether `m17link-fp3-base` becomes the FP3 base; then the radio checks.
