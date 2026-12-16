# Phase 25.1: master checklist

Each item of the Phase 25.1 brief, with its outcome and where the evidence is. "Not done" is stated plainly.

| § | Item | Outcome | Evidence |
|---|---|---|---|
| 4 | Remote audit: SHAs, heads, bases, mergeability, CI, reviews, overlaps, generated files, compatibility | done | [BASELINE.md](BASELINE.md), [PR_REVIEW.md](PR_REVIEW.md), [COMPATIBILITY_MATRIX.md](COMPATIBILITY_MATRIX.md), [OVERLAY_AUDIT.md](OVERLAY_AUDIT.md) |
| 5 | Local rehearsal: every overlay on a pristine pinned tree | done (39 overlays, no fuzz, five profiles built) | [OVERLAY_AUDIT.md](OVERLAY_AUDIT.md) |
| 6 | Storage review | done; 6 findings, 5 fixed, 1 open (sequence wrap) | [STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md) |
| 6 | `ANALYZE_BACKUP.bat` vs `analyze_backup.bat`, case collisions | done: one file, CI calls it by its name, collision check in CI | `tools/repo/check_case_collisions.py` |
| 6 | 500k campaign recorded as INCOMPLETE in 18B | kept as it was | `docs/phase18b/ENDURANCE.md` |
| 6 | Standalone launcher (Windows and Linux) | done | `tools/storage-analysis/run_endurance.py`, `.sh`, `RUN_ENDURANCE.bat` |
| 6 | Checkpoint/resume | investigated, not implemented (reasons recorded) | [STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md) §4 |
| 6 | Full campaign | **run once in full: PASS** (SIMULATION, seed 1, 23.4 min); shorter runs never presented as the campaign | [STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md) §4 |
| 7 | Messenger behaviours; V2 off where it was off | verified; V2 still on only in experimental | [MESSENGER_INTEGRATION.md](MESSENGER_INTEGRATION.md), [COMPATIBILITY_MATRIX.md](COMPATIBILITY_MATRIX.md) |
| 7 | One storage interface with 18B | done: m17a@1.1 | [STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md) |
| 7 | 16 combined simulation scenarios | done | [MESSENGER_INTEGRATION.md](MESSENGER_INTEGRATION.md) |
| 8 | Audio review; limiter study reproduced; production limiter unchanged | done | [AUDIO_REVIEW.md](AUDIO_REVIEW.md) |
| 8 | 40 ms click | root cause found (encoder zero frame); codec unchanged | [AUDIO_REVIEW.md](AUDIO_REVIEW.md) §3 |
| 8 | 22A vs 22B encoder equality | reconciled; 22A sentence corrected | [AUDIO_REVIEW.md](AUDIO_REVIEW.md) §4 |
| 8 | Licensing items kept; module not enabled | done | [AUDIO_REVIEW.md](AUDIO_REVIEW.md) §5 |
| 9 | E.3 states, honest missing data, E.3 × V2, "(status)" | done; "(status)" translated; E.3 not a default | [HOME_E3_REVIEW.md](HOME_E3_REVIEW.md) |
| 10 | Five profiles + A–F with all figures | done | [BUILD_MATRIX.md](BUILD_MATRIX.md), [MEMORY_REPORT.md](MEMORY_REPORT.md), [STACK_REPORT.md](STACK_REPORT.md) |
| 10 | Best combined configuration built twice from independent clean worktrees | done (D) | [REPRODUCIBILITY.md](REPRODUCIBILITY.md) |
| 10 | Storage and audio measured standalone | done (object sizes) | [MEMORY_REPORT.md](MEMORY_REPORT.md) |
| 10 | Promote nothing | nothing promoted; no default changed | [COMPATIBILITY_MATRIX.md](COMPATIBILITY_MATRIX.md) |
| 11 | Gallery: states, EN/HE, dark/light, native, x3, sheets, HTML, PDF, selector; visual inspection | done (120 screens, 120 simulator checks pass); inspected | [gallery](../development/ui-previews/phase25-1/GALLERY.html), [selector](../development/ui-previews/phase25-1/SELECTOR.html) |
| 12 | Full test matrix; skips itemised; flaky tests; dashboard current | done | [TEST_RESULTS.md](TEST_RESULTS.md) |
| 13 | CI: E.3, 19B, 18B, adapter, 22B, case collisions, overlay compatibility, combined build; endurance separate; nothing removed | done | [CI_REPORT.md](CI_REPORT.md) |
| 14 | Merge #14, #13, #12, #11 with merge commits after green CI; develop CI after each | done | [MERGE_LOG.md](MERGE_LOG.md) |
| 14 | Final integration PR, merged after green CI; final develop CI | see [MERGE_LOG.md](MERGE_LOG.md) and [CI_REPORT.md](CI_REPORT.md) | – |
| 15 | STATUS, INDEX, roadmap, register, known issues, hardware matrix, dashboard | done | root documents |
| 15 | `docs/phase25-1/` documents and offline EN/HE dashboard | done | this folder, [INTEGRATION_DASHBOARD.html](INTEGRATION_DASHBOARD.html) |
| 16 | Hardware plan groups A–F; nothing authorised | done | [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md) |
| 17 | Hebrew report with the explicit answers | done | [REPORT_HE.md](REPORT_HE.md) |

## Rules kept

`main` not modified; nothing pushed to `develop` directly; no force-push; no history rewritten; no branch deleted;
no protection setting changed; no CI check weakened or removed; no test disabled; reserves and stack floors unchanged;
`firmware/upstream.lock` unchanged; no hardware, serial port, RF, microphone or external flash touched; no undocumented
flash region assumed free; no persistent location sharing; transmission authorisation still not restored after a
restart; interrupted messages still not resent automatically; no encryption, frequency hopping, new protocol or
on-air change; no release published; real Telegram never used.
