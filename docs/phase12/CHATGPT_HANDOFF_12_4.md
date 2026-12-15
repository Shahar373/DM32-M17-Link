> **Superseded (Phase 16).** Historical hand-off. Current: [docs/phase16/HANDOFF.md](../phase16/HANDOFF.md).

# Handoff — Phase 12.2 to 12.4

Branch `claude/eloquent-meitner-ukhjdw` (draft PR #2, not merged). Firmware commit for the image hashes: **a6470c2**
(see `PERFORMANCE_REPORT_12_4.md`). Nothing was flashed, nothing was transmitted, no real Telegram API was called.

## What changed, by area

| Area | Commits | Docs |
|---|---|---|
| Per-request CSMA record, `view --section m17_csma`, `m17_packet_report.py` | 9463e08 | CSMA_DIAGNOSTICS.md |
| Reason-specific Messenger results EN/HE (toast, Sent list, detail, broadcast note) | 9463e08, f5119a5, a6470c2 | KNOWN_ISSUES 16–17, 23 |
| SDR: stale LSF attribution fixed, candidate/validated counters, NaN guard, dataset cases | bc0e077 | SDR_DECODER_AUDIT.md |
| Offline campaigns (clean 100, mock chat, impairments, endurance), 15 recovery scenarios | bc0e077, later | REGRESSION_CAMPAIGN.md, RECEIVER_RECOVERY.md |
| Telegram COMPACT/DETAILED, `telegram-preview`, diagnostics ZIP, 3 launchers | cca02be | TELEGRAM_FORMATS.md, WINDOWS_VALIDATION.md |
| Studio SDR monitor counters and session summary, screenshots, gallery | ab5a289 | `docs/development/ui-previews/phase12-4/index.html` |
| Upstream review (no pin change), GPS design | docs commit | UPSTREAM_REVIEW_12_4.md, `docs/phase13/` |

## Rules kept

CSMA thresholds, decisions and timing unchanged; no force-send; the diagnostics only observe. DETAILED stays the
Telegram default; existing configurations load unchanged. SYNTHETIC/REPLAY never reach a real chat. Diagnostics ZIP
leaves out token, chat ID, allow-lists, message text and IQ unless asked. UI stack gate kept (≥ 384 B free); no
RTOS stack was shrunk; nothing added to the audio task or ISRs.

## Status words

- HARDWARE_VERIFIED: nothing new. The Phase 12.1 baseline (integration 8636788, 84ef3207…) remains the radio's image.
- BUILD_VERIFIED: all profiles, zero warnings, stack check and preflight for the three RX+TX profiles.
- HOST_VERIFIED / SIMULATION_VERIFIED: host suites, uiSim EN/HE, pytest, CTest, campaigns on SYNTHETIC IQ.
- WINDOWS_CI_VERIFIED: only once the `windows-validation` job of the pushed head is green.
- BLOCKED_BY_HARDWARE: reading `m17_csma` after a real VHF BUSY; the new UI on the radio; real SDR/Telegram runs.

## Next steps for whoever continues

1. The image now on the radio (Phase 12.1, 84ef3207…) has no `m17_csma` section. Reading the record needs an image
   built with `CONFIG_M17LINK_CSMA_DIAG=y` (the m17link RX+TX profiles here). Installing it is the operator's
   decision; the Phase 12.1 image stays available as the recovery baseline.
2. With the new image: one VHF send that ends BUSY, then `m17_packet_report.py --port COMx`. Compare `why` with the
   host simulation fixture.
3. Only then decide anything about the busy line, as a separate, reviewed change.
4. Phase 13: GPS per `docs/phase13/GPS_ARCHITECTURE.md` (explicit one-shot sharing, coarse by default).
