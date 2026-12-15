> **Superseded (Phase 16).** Historical hand-off. Current: [docs/phase16/HANDOFF.md](../phase16/HANDOFF.md).

<!-- SPDX-License-Identifier: MIT -->
# Phase 10 handoff for ChatGPT (architecture and review)

Branch `claude/eloquent-meitner-ukhjdw`, draft PR #2. Phase 9 baseline kept: candidate `b8aa29b`, head `8c52bed`,
diagnostic baseline `fef59f1`, firmware hashes unchanged (no firmware image was rebuilt for release). No history
rewrite, no merge, no hardware, no RF, no real Telegram.

## What to review first

1. `gateway/m17link_gateway/core.py`: the state machine (`TRANSITIONS`), `_dispatch_radio`, `_submit_to_sdk` (the
   transition is now checked before the hand-over), `_recover`, `_on_sdk_state` (evidence rules).
2. `gateway/m17link_gateway/telegram.py`: roles, rate limit, update dedup, `/approve`, the `BotApi` (never run live).
3. `gateway/m17link_gateway/web/server.py`: auth, `BodyLimit`, the WebSocket loop, CSP.
4. `gateway/deploy/`: the unit's hardening, `install.sh`.
5. `tools/gateway_stress.py`: whether its pass criteria are the right ones.

## Decisions taken in Phase 10 (please confirm or overrule)

| # | Decision | Alternative |
|---|---|---|
| D1 | Two gates for every transmission: the gateway's authorization (a person) and Host TX armed on the radio (its operator). The gateway can only *ask* the radio to show the question. | auto-arm (rejected: the brief forbids it) |
| D2 | After a restart, in-flight and pending radio messages lose their authorization. | keep authorization across restarts (faster, but transmits without a fresh look) |
| D3 | A message being transmitted when the link drops becomes FAILED and is retried only by hand, even though it may have gone out. | retry automatically (risks a duplicate transmission) |
| D4 | AWAITING_ACK becomes SENT ("delivery not confirmed") after 300 s; never DELIVERED without a receipt. | |
| D5 | A slow WebSocket client gets a `resync` instead of an unbounded queue. | per-client unbounded buffers |
| D6 | Loopback only by default; remote access through SSH or `tailscale serve`; no TLS in the process. | built-in TLS |
| D7 | Quick reply profiles: host-side, explicit restore with both hashes and a read-back. | sync on connect (rejected: decision 3.2) |
| D8 | Voice messages are files (VMSG over APL), Codec 2 3200 default. | stream voice (out of scope) |
| D9 | No Swagger page (CDN); the OpenAPI JSON stays. | vendor Swagger UI's assets |
| D10 | `simulated-auto` authorization exists only with the simulated radio. | |

## Questions for you

1. Should `/approve all` exist at all, or should Telegram approvals be one at a time?
2. Token expiry: worth adding now (e.g. 90 days), or after the first hardware run?
3. Should the gateway refuse to start with `transport = "serial"` until a person confirms the radio's identity
   (callsign and firmware) once, as a first-run gate?
4. For B1 (a FAILED message that may have gone out): show "may have been transmitted" in the UI, or keep FAILED?
5. Is a Host header allow-list worth the configuration burden for Tailscale users?

## Firmware maintenance in Phase 10

- `c8ca061` quick reply exchange state `.data -> .bss` (its own commit, decision 3.5). Flash: daily -140 B,
  msg-long -532 B, integration -140 B. **RAM unchanged** (daily 183 536 B): it only shrinks the flash
  initialization image; no RAM saving is claimed.
- `qsync_out` not moved: it would need a TNC HAL change; it would save 220 B of real RAM (612 B on msg-long). Left
  for a separate decision.
- `4665a99` SCALED note on the LQ screen (overlay 0302, decision 3.4): +232 B flash on integration only.
  Its change to `core/m17link/m17link_ui.c` was first put in the overlay, but that file is one of ours, copied into
  the tree by `sync_tree.sh`. CI's second `build_profiles.sh` run re-synced it after the overlays were stamped, so
  the host test `run-m17l-lq` ran without the change, and the CI `firmware` job failed from `c8ca061` on. The
  change now lives in `firmware/rf_tree/core/m17link/m17link_ui.c`, and the overlay keeps only upstream files.
  The source is the same, so the images are unchanged.
- `b848b35`: the CI `windows-msvc` job had failed since Session 2, because `m17l_lq.c` used GCC's `__asm__` for
  its compiler barrier unconditionally. It is now guarded with `__GNUC__`, like `m17l_apps.c`. GCC's preprocessed
  source is byte-identical, so the images and hashes are unchanged. Every CI job is green at `b848b35`.
- RTOS priorities unchanged; the FFT-in-RAM build stays diagnostic only (decision 3.3).
