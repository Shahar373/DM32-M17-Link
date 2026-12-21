# RC2.3 Phase A: D1 / DT1 codecs, reporting policy and configuration (isolated firmware modules)

Status: **EXPERIMENTAL, not in any firmware profile.** The modules are portable C in `firmware/apps/`, compiled only by
the host unit tests and by a standalone C-SKY cross-compile. No live TX/RX path, startup code, setting, storage,
release profile or Gateway code calls them. Contract: `docs/rc2-2/RC23_FIRMWARE_HANDOFF.md` of PR #66
([at f47b676](https://github.com/Shahar373/DM32-M17-Link/blob/f47b676/docs/rc2-2/RC23_FIRMWARE_HANDOFF.md), not on develop yet)
(PR #66); its golden vectors are reproduced here byte for byte.

| Module | Role |
|---|---|
| `m17l_d1.{h,c}` | Location D1 (12 B) encoder/decoder; integer units; half-even quantization identical to the Python reference |
| `m17l_dt1.{h,c}` | Device telemetry DT1 (12 B, proposed VD type 9); explicit UNKNOWN for every field; charging and TX power never guessed |
| `m17l_bits.h` | MSB-first bit writer/reader (header only) |
| `m17l_rcfg.{h,c}` | RAM-only configuration: sharing OFF / DIRECTED / BROADCAST, Gateway callsign, v1 / D1, manual / fixed / adaptive, intervals, DT1 on/off, low-battery policy |
| `m17l_rpol.{h,c}` | Reporting policy state machine: recommendations only, explicit commit / cancel |

Build flags `M17L_D1` and `M17L_DT1` default to 0; Phase B ([PHASE_B.md](PHASE_B.md)) links the decoders, receive only, into the experimental profile `m17link-rc23-telemetry`. `m17l_vd.c` is unchanged: today's
firmware still refuses 12-byte LOCATION bodies and VD type 9.

## Behaviour (all HOST-tested)

- **Sharing OFF** is the default and the state after every reboot (`m17l_rpol_init(…, NULL, …)`).
- **DIRECTED** needs a plain station callsign (1..40^9−1); without one the configuration is refused and nothing is
  recommended: there is **no fallback to broadcast**. BROADCAST must be selected explicitly. Directed is an LSF
  destination, **not encryption and not private**.
- Positions only from a valid, fresh (≤ 10 s) fix of the radio's own receiver.
- ADAPTIVE: stationary 300 s, walking 60 s, vehicle 30 s (5-sample mean speed); events (turn ≥ 30° on 3 checks,
  stop, start, GPS recovery after ≥ 10 s) at ≥ `event_min_s` (10 s); low battery ×2, critical: none (policy
  REDUCE). FIXED and MANUAL modes. Manual reports: fresh fix, ≥ 5 s spacing, no automatic allowance used.
- Budgets, separate: positions = bucket 20, refill 100/h **and** ≤ 120 in any rolling hour (exact ring);
  DT1 ≤ 12 in any rolling hour, default every 300 s.
- **Only `m17l_rpol_commit()` consumes an allowance.** A recommendation is made once (then `HOLD_PENDING`), and a
  deferral (busy channel, pending voice or message), a block or `m17l_rpol_cancel()` consumes nothing; the reason
  stays and is recommended again. Configuration changes never reset budgets.
- The module has no radio, callback or queue: it cannot transmit. Manual PTT, messages, ACKs and the Gateway
  budgets are outside it.
- Time: wrapping ms clock; internal monotonic seconds; correct across the 49.7-day rollover (tested).

**Reboot finding (decided in Phase B: the bucket starts empty and a start counts as a DT1, so 120 and 12 hold across reboots; [PHASE_B.md](PHASE_B.md)).** State is RAM only, so the rolling windows restart empty. With the owner's boot
fill of 20 tokens, a reboot inside an hour allows up to **140** positions in that rolling hour (tested: > 120 and
≤ 140); with `boot_tokens = 0` the 120 limit holds across reboots (tested), at the cost of a first report up to 36 s
after sharing is turned on. Sharing is OFF after a reboot in both cases. DT1 likewise: up to 24 across a reboot.

## Tests

| Suite | Kind | Result |
|---|---|---|
| `tests/unit/test_m17l_d1_dt1.c` (ctest `m17l_d1_dt1_unit`) | HOST: golden vectors both ways, quantization, signed edges, saturation, malformed input, configuration | 106 checks, 0 failed (also under ASan/UBSan) |
| `tests/unit/test_m17l_rpol.c` (ctest `m17l_rpol_unit`) | SIMULATION: intervals, turns, duplicate suppression, GPS loss/stale/recovery, jitter, low battery, busy channel, cancel loops, budget exhaustion and recovery, separate DT1 budget, reboot, config changes, clock rollover | 1066 checks, 0 failed (ASan/UBSan) |
| `tests/sdk/test_rc23_firmware_codecs.py` | HOST interop: compiles the C into a driver; golden vectors both ways; malformed; callsign and tag parity with the SDK; seeded random cross-check (3000 D1 + 2000 DT1) against the PR #66 reference when importable | 11 passed with the reference; 9 passed, 2 skipped without it |
| `ctest` (regression) | all C unit tests | 26 / 26 |

## Resources (C-SKY GCC 14.2.0, `-mcpu=ck803s -std=c11 -Os -ffunction-sections -fdata-sections`)

**Standalone objects** (not linked firmware):

| Object | text | data | bss | Largest frame (`-fstack-usage`) |
|---|---|---|---|---|
| m17l_d1.o | 1296 | 0 | 0 | 92 B (`m17l_d1_decode`) |
| m17l_dt1.o | 1216 | 0 | 0 | 104 B (`m17l_dt1_decode`) |
| m17l_rcfg.o | 583 | 0 | 0 | 40 B (`m17l_rcfg_callsign`) |
| m17l_rpol.o | 1702 | 0 | 0 | 52 B (`m17l_rpol_init`); `m17l_rpol_check` 24 B |
| **total** | **4797** | 0 | **0** | — |

- Static RAM: **0** (no static state). Per instance: `m17l_rpol_t` **372 B** on C-SKY (384 B on x86-64), placed by the
  caller; 240 B of it is the exact 120-entry rolling ring (a 61-byte per-minute counter would be a conservative
  alternative). Codecs need a 12-byte buffer and a ≤ 40-byte struct from the caller.
- Deepest call chains (frames from `.su`, libgcc frames not reported): `m17l_d1_decode` 92 + `m17l_d1_rdiv` 36 +
  `__divdi3`/`__moddi3` ≈ **128 B + libgcc**; `m17l_rpol_check` 24 + `m17l_rcfg_dst` 8 + `tick` 4 ≈ 36 B.
- External symbols: libgcc 64-bit helpers `__divdi3 __moddi3 __muldi3 __ashldi3 __lshrdi3`, plus `memset memcpy
  strlen strchr`.

**Linked harness** (a bare `main` calling every API, `--gc-sections`, newlib; NOT the firmware): +7600 B text and
+384 B bss over an empty `main`, of which libgcc `__divdi3` 956 B and `__moddi3` 874 B.

**Linked firmware: not measured** (Phase A adds nothing to any profile). Estimated integration impact: ~4.8 KB flash
for the modules, plus up to ~2 KB for the 64-bit division helpers if not already linked (`m17l_posrep.c` already
divides 64-bit values, so profiles with POSREP probably have them; not verified), plus 372 B RAM for one policy
instance and ≤ ~130 B + libgcc of stack in the calling task. No stack floor or task stack budget was changed; Phase B
must re-run the stack gate.

## Phase B integration points

| Point | Where | What |
|---|---|---|
| Accept D1 / DT1 | `m17l_vd.c` `body_ok`, `m17l_vd.h` | 12 B LOCATION and type 9 only under `M17L_D1` / `M17L_DT1` |
| Inputs | `m17l_rf_glue.c` `p_fix`, `p_battery`, `p_tx_ok` | fill `m17l_rpol_in_t`: fix, fix ms, speed (cm/s), course (cdeg), battery level, busy = !tx_ok or a message/voice pending |
| Timer | `m17l_apps.c` (POSREP timer) | one `m17l_rpol_check()` per second; one `m17l_rpol_t` in `m17l_apps_t` |
| Send + commit | `m17l_msgr_send_location` / `pr_send` | build v1 or D1 per `rec.loc_format`, LSF DST = `rec.dst`; radio accepted → `commit`, else `cancel` |
| DT1 | new sender beside it | `m17l_dt1_battery()`, `m17l_lq_station(gateway)` for RSSI/age/tag, `hal_millis()` uptime; tx_power and charging UNKNOWN until real sources exist |
| Settings | future UI | edit an `m17l_rcfg_t` copy, `m17l_rpol_set_cfg()`; RAM only unless the owner approves storage |

Risks: RF-tree units of speed and course (not verified here); 64-bit helper size; the 372 B instance on a tight RAM
budget; the reboot bound above; checks must run at least every 24 days for the monotonic clock (any running timer
does); legacy radios drop D1/DT1 (by design).

## Gateway return telemetry (design only, not implemented)

What the Gateway could report to its field handheld, every value with an age and an UNKNOWN code:

| Status | Fits | Encoding |
|---|---|---|
| Gateway position, fix age | **D1** as is (the Gateway's own D1, directed to the handheld) | D1 fields |
| RSSI of the handheld measured by the Gateway, its age | **DT1** (role GATEWAY): rssi, kind, age, tag = the handheld's address | DT1 fields |
| Gateway uptime | **DT1** uptime | DT1 |
| External supply voltage | DT1 `bat_mv` **only if genuinely measured** (a Pi has no ADC; the radio's battery reading is not the vehicle supply unless proven) | UNKNOWN otherwise |
| Host connection, Internet, Telegram service | **do not fit DT1**: a separate "GWS1" body (proposed VD type 10) | below |

GWS1 (6 bytes, one frame): `version 2 | host 2 | host_age 8 | inet 2 | inet_age 8 | telegram 2 | tg_age 8 | reserved 16`.
States: 0 unknown, 1 down, 2 up, 3 disabled (Telegram off by configuration is not "down"). Ages: 4 s steps 0-1012 s,
254 older, 255 unknown; the handheld adds its own time since reception. No credentials, chat names or error text ever
go on air. Sent directed to the handheld, at most every 300 s and on change, inside the **existing, unchanged** Gateway
budget (120 TX/h, 360 s/h, 10 % urgent reserve).
