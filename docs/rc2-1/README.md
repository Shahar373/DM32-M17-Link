<!-- SPDX-License-Identifier: MIT -->
# M17Link RC2.1: handheld experience and diagnostics

Experimental preview built on top of RC2. It does not replace RC1 or RC2, and their profiles are unchanged.
Hardware status: **NOT_VERIFIED**. Every result here is BUILD, HOST or SIMULATION.

| Item | Where |
|---|---|
| Profile | `m17link-preview-rc21` = `m17link-preview-reliable-roles` + `CONFIG_M17LINK_DATAONLY=y` + `CONFIG_M17LINK_RC21=y` |
| Overlay | `firmware/overlays/1690-m17link-rc21-handheld.patch` (switch, menu wiring, Hebrew catalog, simulator targets) |
| New firmware code | `firmware/rf_tree/core/m17link/m17link_rc21.{c,h}`; changes in `m17link_ui.c`, `m17link_chats.h`, `m17link_m17menu.c`, `core/ui/m17l_home_e3.c`, `firmware/apps/m17l_apps.{c,h}`, `m17l_msgr.c` |
| Menu audit | [MENU_AUDIT.md](MENU_AUDIT.md) |
| Link Quality | [LINK_QUALITY.md](LINK_QUALITY.md) |
| Message reception data | [RECEPTION_METADATA.md](RECEPTION_METADATA.md) |
| Screens | [screens/contact_sheet.png](screens/contact_sheet.png), `screens/native/`, `screens/pairs/` (before = RC2 `uiSimRole`, after = `uiSimRC21`), archive `screens/rc21_screens.zip` |
| Physical checks | [PHYSICAL_VALIDATION.md](PHYSICAL_VALIDATION.md) |
| Hand-off | [HANDOFF.md](HANDOFF.md) |

Everything RC21 adds sits behind `CONFIG_M17LINK_RC21` (`M17L_RC21` in the apps layer). With the switch off, the
code and data are those of RC2. The switch needs RELIABLE, ROLE, LINKQ and PREVIEW_MENU; the build stops otherwise.

## What changed

- **Main menu:** 1 Radio, 2 Messages, 3 Contacts, 4 Location, 5 Link quality, 6 Device role, 7 Settings,
  8 Diagnostics, 9 Tools. Each top-level task now takes two key presses. Duplicate entries were removed from the
  M17 screen, and Tools still reaches every function it reached before.
- **Link Quality per station:** a list of the stations heard, reported or sent to, at most 12 entries. Each
  station's page separates what this radio measured from what the station reported. Values never measured show
  UNKNOWN or "not measured".
- **Reception data per message:** the signal level is stored with each received packet when it is queued, so a
  message never shows the level of a different, later reception. Sent messages show their attempts on air and the
  time until the receipt came back.
- **Diagnostics:** Device info, a read-only page of radio and link counters, Audio Test, M17 Apps & Link, and
  Radio diagnostics.
- **Role homes:** the Gateway and PC homes show a panel with the host link, host TX state (ARMED, asked, TX
  inhibit, off), channel, last station heard, and RX/TX counts. The Handheld home is unchanged.

Not changed: on-air protocol, encryption, persistent storage (no new flash writes), gateway, SDR, Telegram,
calibration and codeplug, and authorization policy. PTT priority, TX inhibit and the emergency paths are untouched.

## Resources (C-SKY, csky-elf-gcc 14.2.0, BUILD)

Reference = the same profile built without overlay 1690, which is the `develop` equivalent of RC2 without the
PR #42 boot overlay 1675. The RC2 combined candidate (with 1675) is 714,564 B of flash, which is 724 B more than
the reference.

| | Reference | RC2.1 | Diff |
|---|---|---|---|
| Flash | 713,840 B (79.22%) | 719,420 B (79.84%) | +5,580 B |
| Static RAM (incl. heap) | 178,456 B (84.39%) | 178,536 B (84.43%) | +80 B |
| FreeRTOS heap (`ucHeap`, static) | 33,696 B | 33,696 B | 0 |
| Warnings | 0 | 0 | 0 |

The +80 B of RAM is the shared UI text buffer, which grew from 400 to 480 B. The station list and the station page
reuse this buffer instead of having their own. Runtime heap headroom can only be measured on a radio: **not
measured**.

### Stack free per task (static analysis, `make stack-check`; bytes)

| Task | Floor | Reference | RC2.1 |
|---|---|---|---|
| ui | 608 | 640 | 620 |
| radio | 704 | 716 | 716 |
| start | 664 | 676 | 676 |
| host | | 1228 | 1228 |
| input | | 396 | 396 |
| audio | | 1620 | 1620 |
| dmr | | 708 | 708 |
| dmrrf | | 436 | 436 |
| gps | | 988 | 988 |
| prvTimerTask | | 532 | 532 |
| prvIdleTask | | 120 | 120 |
| start-up / irq | | 1544 / 1496 | 1544 / 1496 |

The floors for `m17link-preview-rc21` in `firmware/stack_floors.json` match those of `m17link-preview-reliable-roles`.
No floor was lowered. `tools/fwmatrix/stack_gate.py` reports `ok`.

## Reproducible build

```bash
firmware/scripts/fetch_toolchain.sh && firmware/scripts/fetch_radiofoundry.sh   # as for every profile (pin in firmware/upstream.lock, unchanged)
firmware/scripts/build_profiles.sh m17link-preview-rc21
cd firmware/_work/pr && V=$(../../scripts/build_profiles.sh --vars m17link-preview-rc21)
make BOARD=dm32 BUILD=build/m17link-m17link-preview-rc21 CSKY_GCC_DIR=$PWD/../toolchain/opt/csky-elf/bin/ $V stack-check
sha256sum build/m17link-m17link-preview-rc21/rfoundry_dm32.bin
```

The build identity is the commit time of `HEAD` plus the profile name, so the same commit gives the same SHA256.
The SHA256 for the PR's commit is in the PR description. Do not commit while a build runs. Binaries are not
published.

## Tests

| Test | Label |
|---|---|
| `make -C firmware/_work/pr/tests/host run-m17l-rc21` (22 English checks, 5 Hebrew renders) and the other 19 `run-m17*` suites | SIMULATION |
| `ctest` target `m17l_apps_rc21_unit` (`tests/unit/test_m17l_apps_rc21.c`) | HOST |
| `tests/preview/test_preview_profile.py` (profile is reliable-roles + DATAONLY + RC21, and nothing else) | HOST |
| `python3 tools/rc21/render_gallery.py` (18 screens, 10 in Hebrew, before/after pairs) | SIMULATION |

## Known limits

- The protocol has no remote signal report, so the station page has no "how the other side heard us" value.
- SNR and BER are not measured for packets. The radio shows them as not measured; it does not estimate them.
- A message received inside a voice transmission has no level of its own; its details say so.
- The level is the radio's RSSI reading at the moment the packet is queued. On hardware, check that it matches
  the transmission that carried the packet.
- The Gateway "Last station" comes from this radio's own Link Quality list.
- PR #42 (boot experience, overlay 1675) is not in `develop` and is not part of this build. Once it is merged, the
  two overlays are independent, and the boot overlay adds about 724 B of flash.
