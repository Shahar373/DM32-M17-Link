# Phase 27A review of PRs #16, #17, #18 (SOURCE REVIEW, HOST, CI)

Each PR was read in full (diff, overlays, tests, documents), merged locally in the order #16 → #17 → #18 on top of
`develop` 3112850, built, and run through the regression suites before any remote merge.

## PR #16: Preview 1 UI (Phase 25B, overlay 1200)

- Adds the `m17link-preview` profile (Lean + Home E.3 + Messenger V2 + M17 menu + boot screen A), overlay
  `1200-m17link-preview-menu.patch`, the M17 screen (`m17link_m17menu.c`), tests/preview, docs/phase25b.
- No settings, codeplug or flash writes; no TX path added; the M17 screen only lists and opens existing screens.
- Finding (fixed in 27A, overlay 1500): with the Audio Test also linked, the Tools > M17 Apps & Link list had its own
  Audio Test row, duplicating the M17 screen's row. Phase 27A shows it only when the Preview menu is off.

## PR #17: Audio Test (Phase 22C, overlay 1300)

- `CONFIG_M17LINK_AUDIO_TEST` 0..3 (default 0), pool `CONFIG_M17LINK_AUDIO_TEST_POOL` (default 8192, static .bss).
- The diagnostic route in `m17Voice.c` (`CODEC_DIAG`) feeds `diag_fn` instead of `tx_block`; PTT preempts it through
  `m17VoiceTxStart`. Reviewed: no call from the Audio Test's UI or glue reaches a transmit function; RF TX is never
  started by the audio path (also enforced by `test_glue_reaches_no_radio_heap_file_or_network`).
- Telemetry `ui_m17a_atest_kv` → `m17l_atest_kv`: 22 `atest.*` keys, read through a sequence lock (4 retries, then a
  possibly torn copy is returned and marked). Some counters are read without the lock: Low, display only (KNOWN_ISSUES).
- Its test asserted that no profile turns the Audio Test on. RC1 turns it on in `m17link-preview` as specified, so the
  test now proves that **only** `m17link-preview` does (every profile's `--vars` evaluated).

## PR #18: Device diagnostics (Phase 26A, overlay 1400)

- `CONFIG_M17LINK_DEVDIAG` 0/1/2 (needs `CONFIG_M17LINK_STACK_DIAG`); debug-link views sections 50–53; section 53
  (`m17_diag_atest`) only when DEVDIAG ≥ 2 and the Audio Test ≥ 1; Device info screen `m17d-info`.
- Host collector `tools/device-diagnostics/devdiag.py`: an allowlist of six read-only requests, documented keys only,
  typed `READ` consent (or `--yes`), port name check, no upload. Meets the read-only rule.
- Defects found and fixed in Phase 27A (in the final integration PR):
  1. `make_kit.py` used `Path.read_text/write_text(newline=...)`, Python 3.13 only; the kit check failed on 3.12.
  2. The Windows launchers always paused (CI could not run them); `M17_NOPAUSE` / `M17_NO_OPEN` added, CRLF kept.
  3. An Audio Test failure (`no_memory`, `codec`, `timeout`, `no_mic`) graded PASS; now WARN (PTT preemption and
     `busy` stay PASS).
  4. A full-level radio that left a view unanswered graded PASS and was described as "minimal level"; now WARN,
     "NOT ANSWERED … a partial snapshot".
  5. A junk schema/units value reached the text summary raw (terminal escape sequences possible); now cleaned.
  Tests added for 3–5.

## Result

All three were merged into `develop` with normal merge commits in order (MERGE_LOG.md). None needed a change on its
own branch; the corrections above are in the single Phase 27A integration PR.
