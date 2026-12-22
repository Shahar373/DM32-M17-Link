# Settings persistence (Phase 11.9)

Status: **HOST_VERIFIED** (prototype). It is not in any firmware image, and the radio's flash is never written.

**Since FP2.1** the record (now version 4) is kept by one profile, `m17link-preview-rc2-fp21`, as a key of RadioFoundry's codeplug
settings area: [FP2.1 firmware](../field-preview-2.1/FIRMWARE.md). Every other image still has none of it. What follows is the prototype.

## The problem

M17Link's own choices on the Messages settings screen are lost at power-off. These are the Hebrew keypad layout, final letters, notification style, receipt requests and the route for new messages. The screen's comment already says so ("until the messenger's saved settings hold them, they last until power-off").

RadioFoundry has its own settings ring (`core/settings/settings.h`, records appended to the board's settings area). M17Link must not add fields to that layout without the RadioFoundry maintainers. It also has no approved flash area of its own: `firmware/rf_tree/m17link_apps/m17l_rf_store.c` stays disabled for that reason (docs/architecture/STORAGE.md).

## What was built

- `firmware/apps/m17l_settings.h` / `.c`: a small versioned record, plus its validation, migration and save/load through the existing A/B store `m17l_store` (`m17l_flash_ops_t`).
- `tests/unit/test_m17l_settings.c`: 40 checks (ctest `m17l_settings_unit`) on the RAM flash model `m17l_simflash`, which erases to 0xFF, only clears bits when programming, and can cut the power after N byte writes.
- A guard. `m17l_settings.c` compiles empty without `M17L_SETTINGS_PROTOTYPE`, which only the unit test sets. `build_profiles.sh` fails any image in which `nm` finds an `m17l_set_` symbol ("no settings record prototype in the image: OK").

## Record format

Little endian:

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | magic `M17S` (0x5337314D) |
| 4 | 1 | version (now 2) |
| 5 | 1 | body length n |
| 6 | n | TLV entries: tag (1), length (1), value |
| 6+n | 4 | CRC-32 of bytes 0..6+n-1 (`m17l_crc32`, the messenger image's) |

The largest record is 64 bytes. Version 2 writes 31 bytes.

| Tag | Setting | Range | Default | Since |
|---|---|---|---|---|
| 1 | Own messages ask for a receipt | 0/1 | 1 | v1 |
| 2 | New messages go: 0 packet now, 1 with the next PTT | 0..1 | 0 | v1 |
| 3 | Hebrew keypad: 0 A (alphabet), 1 B (phone) | 0..1 | 0 | v1 |
| 4 | Final letters by themselves | 0/1 | 1 | v1 |
| 5 | Notifications: 0 pop-up and list, 1 list only | 0/1 | 0 | v1 |
| 6 | Minutes before "delivery unknown" | 1..30 | 2 | v2 |
| 7 | Home design (0 = the build's default) | 0..5 | 0 | v2 |
| 0x80-0xFF | Reserved: never kept (see below) | — | — | — |

The defaults are what the radio starts with today, so an empty or unreadable record changes nothing.

## Never kept

The record has no field for anything that puts more on the air by itself or arms a transmitter:

- **Share my position, Share my battery, Send receipts.** The settings screen promises "All off at power-up", and that promise stays.
- **The Host TX arm, Remote TX, and gateway authorization.** These belong to other modules, and their TX protections are not changed (the brief's rules).

Tags 0x80-0x83 name the first group plus the Host TX arm, only so the decoder can recognize them. A record that holds one (corrupted or hand-made) loads with it ignored, and the report counts it (`ignored`). The encoder never writes a tag at or above 0x80. Both behaviors are tested.

## Decoding rules

1. The magic, the length and the CRC must all match, or the result is `BAD` and the defaults are used.
2. A first pass checks that the TLV is well formed to the last byte, and that each known tag is exactly 1 byte long. If either check fails, the result is `BAD` and nothing is taken. A half-understood record never mixes with the defaults.
3. Known tags are taken. A value out of range keeps its default and counts as `clamped`.
4. Unknown tags below 0x80 are skipped (`unknown`), so a newer firmware's record still gives this code the settings it knows (`NEWER`).
5. An older version gives `MIGRATED`: the fields it lacks keep their defaults, and the next save writes the current version.

## Test results (host)

`ctest -R m17l_settings`: 40 checks, 0 failures. Also clean under `-fsanitize=address,undefined` with `-Wall -Wextra -Wpedantic -Wconversion -Werror` on the new files.

| Case | Result |
|---|---|
| Round trip v2, every field changed | identical |
| No record | defaults (`EMPTY`) |
| v1 record | v1 fields kept, v2 fields at defaults (`MIGRATED`); saved again as v2 |
| v3 record with an unknown 3-byte tag | known tags taken, 1 skipped (`NEWER`) |
| 4 values out of range | each at its default; the valid neighbor taken |
| Sharing, receipts and Host TX tags set to 1 | all 4 ignored |
| Every single bit of a v2 record flipped (248 cases) | 248 of 248 rejected; none gave different values |
| Truncated, over-long, wrong-length tag, TLV past the end, dangling tag, version 0 | `BAD`, defaults |
| A/B store: blank, save, save again | defaults, then the first values, then the newer ones |
| Power cut after 0..399 byte writes of a second save | always the old or the new values, never a mix and never the defaults; both outcomes occur |

## Cost if it is ever linked

The record code is 855 bytes of flash on ck803s at -Os (`csky-elf-size`, text) and has no static RAM. A save or load uses one 64-byte buffer on the caller's stack. Without the define the object is 0 bytes, which is what every profile builds today.

## What it would take on the radio (not done)

These are **BLOCKED_BY_HARDWARE** or by decisions, and none were attempted:

- An approved flash area. Either M17Link gets one through `m17l_area_check` (STORAGE.md: aligned, clear of calibration, the codeplug, the settings ring and the recovery areas), or RadioFoundry appends the fields to its own ring. The second is simpler and wear-spread; it is a decision for Shahar and RadioFoundry.
- A save policy: after a delay without changes (as RadioFoundry's `SETTINGS_SAVE_DELAY_MS`), never from the radio task.
- On-device checks: a power cut during a save on real flash, and wear counts.

## Reproducing

```sh
cmake -S . -B build && cmake --build build && (cd build && ctest -R m17l_settings --output-on-failure)
firmware/scripts/build_profiles.sh m17link-integration   # prints "no settings record prototype in the image: OK"
```
