<!-- SPDX-License-Identifier: MIT -->
# Proposed RC2 hardware validation build plan (post-RC1)

Status: **proposal**. Nothing here was built for a radio, flashed, published or tested on hardware. RC1 (source
`1579c0e`) stays the frozen reference and the fallback. All numbers below are HOST builds of the real images.

## 1. What RC2 would contain

| Change | PR | Switch (all off by default) | Overlay |
|---|---|---|---|
| KI-14: received M17 messages only in M17Link's inbox, one banner, Hebrew shown | #24 (merged) | `CONFIG_M17LINK_OWN_M17_INBOX` | 1600 |
| Gateway metadata F1, F3, F5 | #25 (merged) | `CONFIG_M17LINK_GW_META` | 1610 |
| Automatic position reports (periodic and on movement) | #30 (stacked on #26) | `CONFIG_M17LINK_POSREP` | 1620 |
| Session hold for a received call (R2) | #29 | `CONFIG_M17LINK_RX_HOLD` | 1630 |
| Quiet line before host writes (DM32 PTT/data line) | #29 | `CONFIG_M17LINK_HOST_TX_IDLE` | 1630 |
| Test-only: S06 deterministic clock | #28 | — | — |

`m17link-preview-next` turns all five switches on. `m17link-preview` stays the RC1 configuration.

## 2. Combined resource impact (measured, `m17link-preview-next`, C-SKY build)

| Image | Flash (B) | RAM (B) | Stack, tightest free (B) |
|---|---|---|---|
| RC1 `m17link-preview` | 697,356 | 175,888 | UI 640, input 396, dmrrf 436 |
| + KI-14 | +64 | 0 | unchanged |
| + gateway metadata | +868 | +32 | unchanged |
| + position reports (switch on) | +3,680 | +80 | unchanged (UI 640) |
| + session hold | +232 | +16 | unchanged (host 1,228) |
| + quiet host line | +60 | 0 | unchanged |
| **All, `m17link-preview-next`** | **702,280 (+4,924)** | **176,016 (+128)** | UI 640, input 396, dmrrf 436, host 1,228 |
| `m17link-preview` with all merged (switches off) | 697,376 (+20) | 175,888 | unchanged |

- The +20 B in every image are empty i18n slots for the position-report text keys (RadioFoundry keeps one per key in
  each language table). There is no code. It is the only change to the RC1-configuration image; the owner decides
  whether that is acceptable (PR #30).
- Margins of the combined image: flash 198,840 B free of 901,120 (77.9 % used); RAM 35,440 B free of 211,456.
- Stack gate: ok for both images. Preview preflight (`check_preview_preflight.py` against Lean): pass for both.

## 3. Proposed build steps (owner, local, nothing published)

1. Merge order, each after green CI and owner approval: #28, #26, #30, #29. Re-run CI on `develop` after each.
2. On the resulting `develop` commit, build twice from clean trees and compare SHA-256 (the reproducibility check of
   Phase 27A). Do not commit while it runs.
3. Run `stack_gate.py` and the Preview preflight on both images; keep the reports with the SHA.
4. Two candidate images:
   - **RC2-core**: `m17link-preview-next` built at `develop` commit `56d84d4` (after #24 only): KI-14 alone, +64 B.
     The candidate for the next user Preview if stage K passes.
   - **RC2-next**: `m17link-preview-next` at the final `develop` commit: all five switches. For stages G, H and P only.
5. Keep RC1's image, SHA and preflight report at hand for a fallback.

## 4. Hardware stages (operator)

Stop rule for every stage: any PTT that nobody pressed, a latched cable line, a transmission the operator did not
start or authorize, or a crash: stop, power-cycle, go back to RC1, record it.

| Stage | Image | Checks | Source |
|---|---|---|---|
| K | RC2-core | K1–K5: Hebrew banner, "Open" opens M17 > Messages, DMR inbox untouched, DMR messages still arrive, consecutive messages | `REPORT_HE.md` §8 |
| G | RC2-next | G-1…G-6: GET_INFO role, `channel_busy`/`rx_active`, RX_META, `location_vd`, stream quality, role forgotten after 30 s | `GATEWAY_REQUESTS_F1_F5.md` |
| H | RC2-next | H1, H2, **H2b** (host silent through a 2 min call), H4–H6, **H7** (20 s keepalive, 30 min), **H8** (debug link with the quiet line). H3 (0.25 s polling) only if the owner wants the comparison | `VOICE_OVER_CABLE.md`, `SESSION_HOLD_AND_PTT_LINE.md` |
| GPS | RC2-next | G1–G4: fix, sharing with 1600 voice, off after reboot, battery | `HANDHELD_GPS_REPORTING.md` |
| P | RC2-next | G5–G9: periodic reports, movement reports, fix lost, restart turns everything off, TX inhibit and received call block reports | `HANDHELD_GPS_REPORTING.md` |

Order: K first (the Preview candidate). Then H1 before any other cable use. Then G, H, GPS, and P last, because P is
the only stage in which the radio transmits by itself; run it with a second radio or the SDR listening.

## 5. What RC2 does not change

No change to the on-air protocol, regulatory limits, the TX guard, the shared-PTT gate, persistent storage, or
`firmware/upstream.lock`. Location sharing and both position-report settings are off at every power-up. TX
permission is not restored after a restart. Nothing is resent.
