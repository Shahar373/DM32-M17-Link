<!-- SPDX-License-Identifier: MIT -->
# Future feature resource budgets (spec section 11)

Data: [firmware/memory/budgets.json](../../firmware/memory/budgets.json) (inputs) and
[data/budgets.json](data/budgets.json) (scenario totals computed by `tools/memory/make_reports.py` from the
final matrix). The dashboard's "Future budgets" tab shows the same tables.

Labels: **MEASURED**: built for ck803s with `-Os` and sized, or measured as a matrix row. **ESTIMATED**:
from source size, a design document or published figures (cited). **MIXED**: part measured, part estimated.
**POLICY**: a reservation, not a cost. Object-level sizes are before LTO and are usually an upper bound:
LTO tends to remove a little.

None of these features was implemented in this phase. No wire format, encryption rule or radio behavior
changed.

## 1. Items

| ID | Feature | Flash B | RAM B | Stack B | Label | Basis (short) |
|---|---|---:|---:|---:|---|---|
| A | GPS location messaging | 3,000 | 160 | 128 | ESTIMATED | GPS driver, NMEA parser and `position_*` already linked; adds a consent setting, send and view, rate limit |
| B | Station information, 16 stations | 2,000 | 560 | 64 | MIXED | `m17l_station_t` 56 B MEASURED × 10 more; UI estimated |
| C | Persistent user settings | 1,707 | 64 | 76 | MEASURED | `m17l_settings.o` 851 + `m17l_store.o` 856 B text; needs an approved storage area (EXTERNAL_FLASH.md) |
| D | Persistent quick replies | 600 | 0 | 96 | ESTIMATED | uses C; record already serialized for QR_GET/QR_SET |
| E | 160-byte messages (`CONFIG_M17LINK_MSG_LONG`) | 368 (integration), 372 (lean) | 3,000 | 0 | MEASURED | B21 − B00 and B21L − B18 |
| F | Recorded voice messages, RAM pool (15 s at 3200, 30 s at 1600) | 2,978 | 6,352 | 28 | MIXED | `m17l_vmsg.o` 978 B MEASURED; pool 6,352 B from the design |
| G | More Hebrew UI work | 8,000 | 256 | 64 | ESTIMATED | about 70 % of the Hebrew support cost so far |
| H1 | Application crypto, symmetric (AES-256, CMAC, CTR) | 1,100 | 240 | 164 | MEASURED | AES 760 B + CMAC 276 B, measured; CTR estimated at 64 B |
| H2 | Application crypto, asymmetric (key agreement, signatures) | 10,000 | 700 | 1,300 | ESTIMATED | p256-m and ocrypto published figures; low confidence for Monocypher |
| I | Message authentication, HMAC-SHA256, 16 peer keys | 200 | 544 | 404 | MEASURED | `hmac_sha256` 190 B; SHA-256 already linked |
| J | More protocol metadata | 1,000 | 128 | 64 | ESTIMATED | about 100-200 B per field |
| K | Host diagnostics (KISS GET_HEALTH, GET_LQ) | 1,200 | 64 | 160 | ESTIMATED | two read-only opcodes |
| L | Safety margin, never spent | 32,768 | 8,192 | 0 | POLICY | see 3 |

E is the only feature that was built. Its RAM cost (3,000 B, all `.bss`) is the same in both profiles.
Diffing the B21 and B00 input sections gives the split:
- the messenger state `.bss.app`: +2,056 B (the stored message texts);
- the quick-reply sync buffers `qsync` and `qsync_out`: +392 B each;
- the compose and detail text buffers `c_text` and `d_text`: +80 B each.

Its flash cost is small because the code paths already exist and only the length limits change.

## 2. Scenarios

Free space is what the measured image leaves: RAM free excludes the 33,152 B FreeRTOS heap, which is
already counted as used. "Left" = free − scenario total, where the total includes L.

| Scenario | Items | Flash need | RAM need | integration left (flash / RAM) | lean left | lean-net left |
|---|---|---:|---:|---|---|---|
| MINIMAL | A C D I K L | 39,475 | 9,024 | 109,841 / 18,232 | 225,997 / 38,128 | 197,913 / 28,584 |
| BALANCED | A B C D E G H1 I J K L | 51,943 (lean: 51,947) | 13,208 | 97,373 / 14,048 | 213,525 / 33,944 | 185,441 / 24,400 |
| FULL FEATURE | all, A-L | 64,921 (lean: 64,925) | 20,260 | 84,395 / 6,996 | 200,547 / 26,892 | 172,463 / 17,348 |

All three scenarios fit, with L reserved, in all three profiles. FULL FEATURE on the integration profile
leaves 6,996 B of RAM beyond the 8 KiB margin. That is less than one item F pool, so integration has room
for full features only once. Lean leaves 26,892 B.

## 3. The margin (item L)

L is reserved in every scenario and is not spent to make one fit:

- **RAM 8 KiB**:
  - Heap low-water is one physical reading (6,776 B free at the time). It is not the worst case.
  - Static stack margins go down to 76 B beyond the 128 B margin (dmrrf in integration).
  - Hardware high-water marks are still pending ([STACK_REPORT.md](STACK_REPORT.md)).
- **Flash 32 KiB**: bug fixes, upstream rebases and the size of a rollback-safe update.

## 4. Stack: the limit that bites first

Static RAM fits. Stack depth is where H2 and, to a lesser degree, I can fail. M17Link messaging runs in
the UI task (`ui_task > ui_app_tick > ui_m17link_tick > ui_m17a_tick > m17l_rf_apps_poll > m17l_apps_poll …`,
from the B18 call graph). That task's static headroom beyond the 128 B margin is:

| Profile | ui task stack | deepest chain | free beyond margin |
|---|---:|---:|---:|
| integration (B00) | 2,064 | 1,476 | 392 |
| lean (B18) | 2,064 | 1,452 | 416 |
| lean-net (B19) | 2,064 | 1,452 | 416 |

- Items A, B, C, D, E, F, G, J and K need 0-160 B. That fits wherever the call lands.
- **I** (404 B) fits in lean (416) and does not fit in integration (392), if it is called at the depth of
  the current deepest chain. A shallower call site fits. The real depth comes from the call graph after
  implementation (`tools/stack_check.py`).
- **H2** (about 1,300 B) does not fit in the UI task in any profile. It needs its own task, or work moved out
  of the UI task. A signature also takes tens of milliseconds on this core, which the UI and audio tasks must
  not block for. Production stacks were not changed in this phase; a stack increase for H2 would be a
  separate, measured decision.

## 5. Encryption feasibility (spec section 11, H)

- **Measured (H1, I):** AES-256 encrypt 328 B, key setup 176 B, S-box 256 B, CMAC 226 + 50 B, HMAC 190 B,
  all ck803s `-Os`. SHA-256 (about 984 B) is already linked in every image.
- **DMR AES is not M17 application crypto.** `dmrAes.o` implements DMR privacy with DMR key handling and
  framing. Lean does not link it at all (privacy off). Application-level M17 crypto would need its own keys,
  mode, nonce rules and a versioned wire format. Nothing here changes the existing encryption rules.
- **Estimated (H2):** asymmetric crypto is the expensive part: about 10 KB of flash, 700 B of RAM and about
  1.3 KB of stack.
- **Conclusion:** symmetric authentication or encryption is cheap in memory on any profile. Asymmetric
  crypto fits in flash and static RAM but needs a stack decision first.

## 6. GPS feasibility (A)

GPS is already a mandatory feature, and every profile links its driver, NMEA parser and position code.
Location messaging adds about 3 KB of flash and 160 B of RAM (ESTIMATED). It needs explicit operator
consent. A location history in external flash would also need an approved storage area
([EXTERNAL_FLASH.md](EXTERNAL_FLASH.md)).

## 7. Recorded voice message feasibility (F)

- **RAM pool (as budgeted):** 6,352 B. It fits in every profile, but in integration it takes most of what is
  left after L.
- **Flash-backed store:** adds `m17l_log` (2,267 B MEASURED, stack 136 B) and an approved external flash
  area. No such area exists today ([EXTERNAL_FLASH.md](EXTERNAL_FLASH.md) §6), so this option waits for the
  storage decision.
- Codec frames are stored as received. No codec material is part of this repository.
