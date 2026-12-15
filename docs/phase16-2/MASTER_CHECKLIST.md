# Phase 16.2 master checklist

Branch `fix/application-stabilization`, from `develop` at `4f93987` (verified clean on 2026-12-15).
This file is updated as work lands so the session survives restarts. Labels: HOST, SIMULATION, SYNTHETIC, HARDWARE.

| # | Item | State | Evidence |
|---|---|---|---|
| 0 | Baseline 120-min active endurance run on the unmodified `4f93987` tree (isolated copy) | done (SIMULATION) | [ENDURANCE.md](ENDURANCE.md), `data/endurance_baseline120.json` |
| 1 | K7 firmware binaries out of normal CI | done | `34cf802`; `tests/tools/test_ci_policy.py`; [KNOWN_ISSUES_REVIEW.md](KNOWN_ISSUES_REVIEW.md) |
| 2 | K13 conftest collisions | done | `34cf802`; `apps` CI step "ONE pytest process" |
| 3 | IR-7 `repeat` through `make_source()` | done | `34cf802`; [IR_VERIFICATION.md](IR_VERIFICATION.md) |
| 4 | K12 legacy tokens without expiry | done | `8014c8e`; `tests/gateway/test_k12_legacy_tokens.py` |
| 5 | K18 Station Map retention | done (API `160e69c`, UI `9ae9c43`) | `tests/station_map/test_k18_retention.py`; screens 16–17 |
| 6 | K11 Studio launches Station Map / service hub | done | `630969d`, `120b4ba`; [STUDIO_INTEGRATION.md](STUDIO_INTEGRATION.md) |
| 7 | K16 Windows device lock tests + Windows CI | done for CI | `0ca066f`, `ec19ad8`, `988cb0a`; `windows-apps` job |
| 8 | IR-1..IR-9 re-verification | done | [IR_VERIFICATION.md](IR_VERIFICATION.md) |
| 9 | Windows launchers | done | `ec19ad8`; [WINDOWS_INSTALLATION_HE.md](WINDOWS_INSTALLATION_HE.md) |
| 10 | Raspberry Pi readiness, 24 h runner | done on HOST; not run on a Pi | `62e3fde`; [RASPBERRY_PI_READINESS.md](RASPBERRY_PI_READINESS.md) |
| 11 | Performance investigation | done | `62e3fde`; [PERFORMANCE.md](PERFORMANCE.md) |
| 12 | Post-change 120-min endurance run + scale runs | done (SIMULATION) | [ENDURANCE.md](ENDURANCE.md) |
| 13 | Screenshots + offline gallery | done (23 screens) | `506be22`; [UI_REVIEW.md](UI_REVIEW.md) |
| 14 | CI changes | done | [CI_REPORT.md](CI_REPORT.md) |
| 15 | Documents + Hebrew report | done | this folder; [REPORT_HE.md](REPORT_HE.md) |
| 16 | PR to develop | open, not merged | [Shahar373/DM32-M17-Link#4](https://github.com/Shahar373/DM32-M17-Link/pull/4) |

## Documents

[APPLICATION_AUDIT](APPLICATION_AUDIT.md) · [ARCHITECTURE](ARCHITECTURE.md) · [KNOWN_ISSUES_REVIEW](KNOWN_ISSUES_REVIEW.md) ·
[IR_VERIFICATION](IR_VERIFICATION.md) · [STUDIO_INTEGRATION](STUDIO_INTEGRATION.md) ·
[STATION_MAP_INTEGRATION](STATION_MAP_INTEGRATION.md) · [WINDOWS_INSTALLATION_HE](WINDOWS_INSTALLATION_HE.md) ·
[RASPBERRY_PI_READINESS](RASPBERRY_PI_READINESS.md) · [APPLICATION_LIFECYCLE](APPLICATION_LIFECYCLE.md) ·
[DATABASE_AND_RETENTION](DATABASE_AND_RETENTION.md) · [PERFORMANCE](PERFORMANCE.md) · [ENDURANCE](ENDURANCE.md) ·
[CI_REPORT](CI_REPORT.md) · [TEST_RESULTS](TEST_RESULTS.md) · [INTEGRATION_REQUESTS](INTEGRATION_REQUESTS.md) ·
[HARDWARE_CHECKLIST](HARDWARE_CHECKLIST.md) · [UI_REVIEW](UI_REVIEW.md) · [HANDOFF](HANDOFF.md) · [REPORT_HE](REPORT_HE.md)
