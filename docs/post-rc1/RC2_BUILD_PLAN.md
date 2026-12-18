<!-- SPDX-License-Identifier: MIT -->
# Proposed RC2 hardware validation build plan (post-RC1)

Status: **prepared, not built for a radio**. All five post-RC1 PRs are merged into `develop` (final merge `7b9e233`). Nothing
here was flashed, published or tested on hardware. RC1 (source `1579c0e`) stays the frozen reference and the fallback.
All numbers are builds of the real images (BUILD), not hardware results.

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

## 3. Verification done on `develop` 7b9e233 (HOST/BUILD)

| Check | Result |
|---|---|
| Merge order | #28 `a741944`, #26 `f78a681`, #30 `7c523e4`, #29 `7b9e233`; develop CI green on each merge |
| Reproducible build | two builds from clean trees (`build/` removed, overlays reset) of the same commit: `m17link-preview-next` SHA-256 `9d6cd0cb876f809a1fa6dd5d42e1cdfa069b4459c2e38969c77b61fc9a7e2e7f`, `m17link-preview` `14fa3ac54599a6bb3019b9799152152611b796b65ca47d1ac530cb29f5e1de59`, identical both times |
| Frozen RC1 still reproducible | built from its own revision `1579c0e` with the current toolchain and RadioFoundry pin: 697,356 B, SHA-256 `9cccd8fc258a3dd593c1e77bd26a05cb69f8f826c83e46997418b38b6339cd6e`, equal to the recorded RC1 image |
| Stack gate | ok for both images; free bytes unchanged in every task (ui 640, input 396, dmrrf 436, host 1,228, radio 716) |
| Preview preflight vs Lean | pass for both (misses only Lean's network features) |
| Regression | ctest, `tests/preview`, SDK, RF host suite and `run-m17l-next` pass in CI and locally on the PR branches |

GPS v2 (PR #37) adds, over the table in section 2: **+1,528 B flash, +16 B RAM** for `m17link-preview-next` (703,808 /
176,032) and +28 B (eight translation slots) for `m17link-preview` (697,404, +48 B over RC1 in total). Stack unchanged.

## 4. Build candidates

- **RC2-core**: KI-14 only, `m17link-preview-next` at `develop` `56d84d4` with the other switches off: +64 B over RC1.
  Minimal regression reference.
- **RC2-next**: all switches, final `develop` after #36/#37. The preferred next engineering candidate.
- RC1: the image, SHA and preflight stay available; it is rebuilt bit-identical from `1579c0e`.

## 4a. Installation and recovery plan (operator, nothing published)

1. Before anything: read the radio's program flash back and keep the backup (offline preflight kit, stage B). Keep the
   RC1 image and its SHA next to the RC2 image and its SHA.
2. Install RC2-core first by the same procedure as RC1. Run stage K. Only then RC2-next.
3. Recovery: re-install RC1 by the same procedure (the RC1 image is reproducible from `1579c0e`); if the radio does
   not boot, use the bootloader/recovery path in `docs/hardware/RECOVERY.md` and the backup from step 1.
4. Stop rule: any PTT nobody pressed, a latched cable line, a transmission the operator did not start, or a crash:
   stop, power-cycle, go back to RC1, record it.
5. Nothing here is flashed or published by an automated session.

## 5. Hardware stages (operator)

Stop rule for every stage: any PTT that nobody pressed, a latched cable line, a transmission the operator did not
start or authorize, or a crash: stop, power-cycle, go back to RC1, record it.

| Stage | Image | Checks | Source |
|---|---|---|---|
| K | RC2-core | K1–K5: Hebrew banner, "Open" opens M17 > Messages, DMR inbox untouched, DMR messages still arrive, consecutive messages | `REPORT_HE.md` §8 |
| G | RC2-next | G-1…G-6: GET_INFO role, `channel_busy`/`rx_active`, RX_META, `location_vd`, stream quality, role forgotten after 30 s | `GATEWAY_REQUESTS_F1_F5.md` |
| H | RC2-next | H1, H2, **H2b** (host silent through a 2 min call), H4–H6, **H7** (20 s keepalive, 30 min), **H8** (debug link with the quiet line). H3 (0.25 s polling) only if the owner wants the comparison | `VOICE_OVER_CABLE.md`, `SESSION_HOLD_AND_PTT_LINE.md` |
| GPS | RC2-next | G1–G4: fix, sharing with 1600 voice, off after reboot, battery | `HANDHELD_GPS_REPORTING.md` |
| P | RC2-next | G5–G9: periodic reports, movement reports, fix lost, restart turns everything off, TX inhibit and received call block reports; with #37: manual send, accuracy limit, "M17 POS" title | `HANDHELD_GPS_REPORTING.md` |
| pre-RC2 | RC1 | the 15-minute outdoor GPS test on the radio as it is now | `GPS_VALIDATION_GUIDE_HE.md` (#36) |

Order: K first (the Preview candidate). Then H1 before any other cable use. Then G, H, GPS, and P last, because P is
the only stage in which the radio transmits by itself; run it with a second radio or the SDR listening.

## 6. What RC2 does not change

No change to the on-air protocol, regulatory limits, the TX guard, the shared-PTT gate, persistent storage, or
`firmware/upstream.lock`. Location sharing and both position-report settings are off at every power-up. TX
permission is not restored after a restart. Nothing is resent.
