# Phase 27A overlay audit (SOURCE REVIEW, BUILD)

The overlays apply in number order to the pinned RadioFoundry tree (`56417e3e`) with
`firmware/scripts/build_profiles.sh --prepare`. Rehearsed on a pristine tree: 0001 … 1400 and 0001 … 1500 both apply
cleanly (prepare stamps `2cd341d6ae05` and `6ff517a18d8c`).

| Overlay | From | Touches | Default | Notes |
|---|---|---|---|---|
| 1200-m17link-preview-menu | PR #16 | Hub 8 → the M17 screen, the Preview defines, host sims | off (`CONFIG_M17LINK_PREVIEW_MENU`) | Preview only |
| 1300-m17link-audio-test | PR #17 | m17Voice diag route, Audio Test screens, Tools row, sims | off (`CONFIG_M17LINK_AUDIO_TEST ?= 0`) | no codec/limiter default changed, no upstream.lock |
| 1400-m17link-devdiag | PR #18 | debug-link sections 50–53, Device info screen, sims | off (`CONFIG_M17LINK_DEVDIAG`) | read-only views |
| **1500-m17link-rc1-integration** | Phase 27A | `core/ui/ui_menus.c` (one `#if`), `tests/host/Makefile` (uiSimRC1, `run-m17l-rc1`) | no effect unless the Preview menu and the Audio Test are both on | 46 lines |

Overlay 1500 is named without "preview" on purpose: `tests/preview` requires every preview-named overlay to sit in
1200–1299 (Phase 25B's session range). The M17 screen's two new rows are in `firmware/rf_tree` (synced into the tree by
`sync_tree.sh`), not in an overlay.

Checks performed: no overlay writes settings, codeplug or flash; none changes `upstream.lock`, the limiter (28000),
the on-air protocol, regulatory limits or persistent storage; each new `CONFIG_*` defaults to off so every profile but
`m17link-preview` builds as before (BUILD_MATRIX.md: their images differ from Phase 25.1 only by the shared
translation strings).
