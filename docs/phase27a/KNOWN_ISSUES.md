# Phase 27A known issues and severity classification

Severity: **Blocker** stops RC1 from going to the owner; **High** must be closed or explicitly accepted by the owner
before installing; **Medium** worth fixing before a release; **Low** cosmetic or limited; **Info** a fact to know.

| # | Severity | Issue | Evidence | Disposition |
|---|---|---|---|---|
| KI-1 | High (process) | Most of RC1 is untested on the radio. 2026-12-17: the operator reports install, boot, M17 packet TX and RX, Hebrew inbox and Telegram both ways ([OPERATOR_HARDWARE_RESULTS.md](OPERATOR_HARDWARE_RESULTS.md); operator-reported, no logs in the repo). The rest is SOURCE REVIEW, HOST, BUILD, SIMULATION, SYNTHETIC, CI | operator report | Phase 27B plan (56 tests) for the rest |
| KI-2 | High (process) | Recovery route R1 rehearsed on the emulator only, never run on this radio (F-REC-1) | RECOVERY.md | Owner accepts or closes before install; double backups |
| KI-3 | Medium | 2026-12-17: the operator reports RC1 installed. The installed bytes are not yet confirmed against `9cccd8fc…` (`installed_firmware_confirmed` stays `false` in dm32_identity.json until a read-back matches) | operator report | read-back comparison with the offline kit (`5_CHECK_READBACK_FILE.bat`); stage B of the kit PENDING |
| KI-4 | Medium | c2fx 3200 table licence grant still open | LICENSING_STATUS.md | Private evaluation only; nothing published |
| KI-5 | Low | Radio task 716 B static free (Lean 736, floor 704); start task 676 (floor 664). The static tail through the tick hook is infeasible in task context (≈ +168 B) | STACK_REPORT.md | Runtime check K1/K3 |
| KI-6 | Low | `tools/memory/menu_audit.sh` does not cover the Preview menu | SOURCE REVIEW | covered by tests/preview and the RC1 simulator flows |
| KI-7 | Low | Audio Test run screen body lines are left-aligned in Hebrew | gallery | cosmetic (Phase 22C layout) |
| KI-8 | Low | Some Audio Test counters are read outside the sequence lock; a display can show a value one block stale | SOURCE REVIEW | display only |
| KI-9 | Low | Simulator limitation: Remote TX in `ml_sim` survives `reboot` (on the radio the grant is RAM-only and starts off) | SIMULATION | radio test E5/M2 |
| KI-10 | Info | RAM 83.18 %, inside the 85 % planning target; 27,376 B over the mandatory 8 KiB reserve | MEMORY_REPORT.md | no more modules in Preview |
| KI-11 | Info | Random key presses can reach the operator's own Remote TX switch and the messenger's Send (by design: the radio's own keys are the operator). Nothing arms the host link | STABILITY_TESTS.md | — |
| KI-12 | Info | Existing integration/experimental profiles exceed the 82 %/85 % planning targets (unchanged by 27A; mandatory reserves met) | BUILD_MATRIX.md | not Preview |
| KI-13 | Info | Upstream (pinned RadioFoundry): `core/satellite/ui.c` posts `UI_EV_SAVE_FAILED` with text in the union the UI reads as a key, the pattern of the simulator defect F-8. Not compiled in RC1 (`CONFIG_SATELLITE_TLE=n`) | SOURCE REVIEW | report upstream; nothing in RC1 |
| KI-14 | Medium | Each received M17 message is processed twice: by M17Link (UTF-8; M17 → Messages shows Hebrew correctly) and by RadioFoundry's shared inbox, which keeps Latin-1 only (Hebrew becomes placeholders) and appears as the **DMR messages** screen with its own notification. Operator observation corrected 2026-12-17: the placeholder notification belongs to the DMR messaging interface. `*` vs `?` not explained | operator report (hardware), SOURCE REVIEW, SIMULATION reproduction | [HEBREW_NOTIFICATION_BUG.md](HEBREW_NOTIFICATION_BUG.md); fix behind `CONFIG_M17LINK_OWN_M17_INBOX` (profile `m17link-preview-next`, post-RC1, HOST/SIMULATION only); RC1 image unchanged |

## Fixed in Phase 27A

| # | Was | Fix |
|---|---|---|
| F-1 | Duplicate Audio Test row (M17 screen and M17 Apps & Link) | overlay 1500 |
| F-2 | `make_kit.py` Python 3.13-only | `open(..., newline="")` |
| F-3 | Launchers always paused | `M17_NOPAUSE`, `M17_NO_OPEN` |
| F-4 | Collector graded Audio Test failures PASS | WARN |
| F-5 | Collector graded a partial full-level snapshot PASS | WARN + "NOT ANSWERED" |
| F-6 | Raw schema/units values in the summary | cleaned |
| F-7 | Phase 22C test forbade any profile enabling the Audio Test | now: only m17link-preview may |
| F-8 | Simulator zone-edit stub posted text where the UI reads a key: ASan SEGV in the 60-minute endurance run (seed 60, chunk 696). Simulator only; the radio posts a key | overlay 1500 (host simulator), regression case `zone_refused_toast`; endurance repeated |

No Blocker is open.
