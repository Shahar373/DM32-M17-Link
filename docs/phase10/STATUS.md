<!-- SPDX-License-Identifier: MIT -->
# Phase 10 status: offline development (gateway, networking, voice messages, reliability)

Date: 2026-12-14. Branch `claude/eloquent-meitner-ukhjdw` (draft PR #2). **Nothing ran on a physical radio, a
Raspberry Pi or a real Telegram bot. No firmware was flashed, no RF was transmitted, no external message was sent.**

Labels: HOST_VERIFIED (tests on the development machine), SIMULATION_VERIFIED (against `peer_sim` virtual radios and
the mock Telegram), BUILD_VERIFIED, UNVERIFIED (not yet run where it matters).

| Area | Status | Where |
|---|---|---|
| Gateway core: router, state machine, store and forward, TTL, dedup, recovery | SIMULATION_VERIFIED | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Radio adapter (exclusive serial, reconnect, arm request only) | SIMULATION_VERIFIED; real radio UNVERIFIED | `radio.py` |
| SQLite database, migrations, retention, backup/restore | HOST_VERIFIED | [DATABASE.md](DATABASE.md) |
| Telegram: mock | SIMULATION_VERIFIED | [TELEGRAM.md](TELEGRAM.md) |
| Telegram: production adapter | written, reviewed, UNVERIFIED (never talked to Telegram) | |
| REST API + WebSocket | HOST_VERIFIED | [API.md](API.md) |
| Dashboard, 13 pages, he/en, RTL, mobile, no CDN | HOST_VERIFIED (Playwright, screenshots) | [WEB_DASHBOARD.md](WEB_DASHBOARD.md) |
| Voice messages (Codec 2 3200/1600, VMSG, transfer) | SIMULATION_VERIFIED | [VOICE_MESSAGES.md](VOICE_MESSAGES.md) |
| Quick reply profiles (backup, manual restore, read-back) | SIMULATION_VERIFIED | [QUICK_REPLY_PROFILES.md](QUICK_REPLY_PROFILES.md) |
| Studio voice tab | HOST_VERIFIED (offscreen Qt) | |
| Linux deployment (systemd, venv, scripts) | isolated install HOST_VERIFIED; `systemd-analyze` clean; Pi UNVERIFIED | [RASPBERRY_PI_INSTALLATION.md](RASPBERRY_PI_INSTALLATION.md) |
| ARM64 | dependency wheels checked for aarch64/cp311; nothing run on ARM | |
| Offline demo (11 scenarios) | SIMULATION_VERIFIED, 11/11 | [OFFLINE_SIMULATION.md](OFFLINE_SIMULATION.md) |
| Reliability and stress | SIMULATION_VERIFIED on x86 | [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md) |
| Security review | done; 6 findings fixed | [SECURITY.md](SECURITY.md) |
| Firmware: qsync `.data -> .bss` | BUILD_VERIFIED (flash -140 B daily, RAM unchanged) | [CHATGPT_HANDOFF.md](CHATGPT_HANDOFF.md) |
| Radio UI: SCALED note on LQ screen (0302) | BUILD_VERIFIED, uiSim | |

Bugs found by Phase 10's own testing and fixed: repeated transmission after a radio reconnect (high), WebSocket event
loss, unauthenticated large bodies, SIGTERM not closing the database, a CDN page, CSP gaps, an SDK id map that grew
with every no-receipt message, three right-to-left layout defects in the dashboard, and (simulation only) unbounded
station logs and stations that did not acknowledge files in the interactive demo. One CI regression was mine: the
SCALED note's change to an M17Link-owned source lived in an overlay, and a re-sync overwrote it (CI `firmware` job
red from `c8ca061` until the fix).

Known issues: [KNOWN_ISSUES.md](KNOWN_ISSUES.md). Handoff: [CHATGPT_HANDOFF.md](CHATGPT_HANDOFF.md).
