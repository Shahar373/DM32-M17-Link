<!-- SPDX-License-Identifier: MIT -->
# Known issues after Phase 16.1

Issues open after this phase, with their evidence. The Phase 16 list ([docs/phase16/KNOWN_ISSUES.md](../phase16/KNOWN_ISSUES.md))
still applies. This list adds to it.

| ID | Issue | Kind of evidence | Impact | Class | Next step |
|---|---|---|---|---|---|
| K16.1-1 | Nothing from Phase 16.1 has run on a radio: stack margin, `m17_stack`, the RAM savings | — | The static and host results may not match the radio | — | [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md), owner supervised |
| K16.1-2 | The idle task has the least static headroom: 120 B beyond the checker's 128 B margin. It is RadioFoundry's `configMINIMAL_STACK_SIZE`, and the deepest path is the kernel assert → crash capture | STATIC | Low: within the rule; the capture path runs only on an assert | B | Upstream decision |
| K16.1-3 | The host task (`m17link_view`, `m17link_status`) and the receiver (`lq_rssi`) read the UI task's `radio_view_t` copy (`ui_view()`) without a lock. A torn read can mix two refreshes | STATIC (source read) | Low: one stale or mixed field in a status reply or a link-quality figure; no control decision depends on it | B | A snapshot under the view's refresh lock, if one is added upstream |
| K16.1-4 | `m17link-experimental` ui task 628 B free, 12 B short of the 640 B target | STATIC | Low | D | 12 more words (48 B RAM) if the owner wants it |
| K16.1-5 | The static checker counts 91 functions without a call graph as 64 B each, and 2 indirect calls are unresolved (`dmrPrivacyApplyBurst`, `hrc7000_audio_bits`) | STATIC | The figures could understate a path through those | B | Runtime high-water on the radio (`m17_stack`) as the cross-check |
| K16.1-6 | High-contrast theme: mode chip text (M17, DMR, FM, the codec label) reported invisible by the layout check | SIMULATION | Cosmetic; one theme | B | Upstream theme colors |
| K16.1-7 | Boot splash: "LINK" and "M17" touch | SIMULATION | Cosmetic (word mark) | B | None planned |
| K16.1-8 | "Band scope (RX only)" is shortened in the middle on 240 px wide status screens (integration only) | SIMULATION | Cosmetic | B | A shorter label in a later UI pass (needs both catalogs) |
| K16.1-9 | `m17-full-exp` (lab) leaves 2.4 KiB flash and 3.3 KiB RAM beyond the reserve | BUILD | None for daily use (lab profile) | D | Unchanged; not a daily image |
| K16.1-10 | Reproducible builds depend on the commit time of `HEAD` (`RFOUNDRY_GIT_TIME`). Two builds of different commits never match, even with no source change | BUILD | Records must name the commit | B | Documented in [REPRODUCIBILITY.md](REPRODUCIBILITY.md) |
| K16.1-11 | `tests/tools/test_phase9_kit.py` needs pyserial, PySide6 and the system's EGL library (`libegl1`). Without them it fails on the environment, not on the code | HOST | Local runs only; CI installs them | B | Noted in [TEST_RESULTS.md](TEST_RESULTS.md) |
| K16.1-12 | `tests/memory` skips 6 tests whose builds (B00, B18, B19) were not measured in this phase | HOST | No check of those three Phase 15 measurements | B | `tools/memory/build_matrix.sh B00 B18 B19` when needed |
