<!-- SPDX-License-Identifier: MIT -->
# M17Link RC2.1: handheld experience and diagnostics

Experimental preview built on top of RC2. It does not replace RC1 or RC2, and their profiles are unchanged.
Hardware status: **NOT_VERIFIED**. Every result here is BUILD, HOST or SIMULATION.

| Item | Where |
|---|---|
| Profile | `m17link-preview-rc21` = `m17link-preview-reliable-roles` + `CONFIG_M17LINK_DATAONLY=y` + `CONFIG_M17LINK_RC21=y` |
| Overlays | `firmware/overlays/1690-m17link-rc21-handheld.patch` (switch, menu wiring, Hebrew catalog, simulator targets); `1691-m17link-rc21-home.patch` (status strip, hint row and banner colors, new Hebrew strings, `run-m17l-rc21-home`) |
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

## Home screen (overlay 1691)

The home screen follows the owner's design direction: a black background, white primary text, grey secondary text,
dark navy bars and thin separators. The screens are in `screens/home/`: `home_contact_sheet.png`, `native/`
(240x320, 22 states, 8 of them also in Hebrew) and `pairs/` (RC2 before, RC2.1 after). All of them are SIMULATION.

| Area | What it shows |
|---|---|
| Status bar | Navy with white text. It turns green with **RX** while receiving and red with **TX** while transmitting (`RS_TX` only, never for a PTT that is refused or waiting). Existing icons: unread envelope and count, keypad lock, GPS state, signal bars and battery (amber when low) |
| Channel | Zone, the UTC clock (only with a GPS fix) and `CH 3/16`. The channel name is in the large font when it is Latin and fits; otherwise, as with Hebrew, it uses the medium font. The frequency with MHz follows, and `TX 458.625` on a split channel. The VFO keeps the large frequency first |
| Parameters | Mode tag, then CAN, voice mode (3200 or V+D 1600), destination and the power level the radio reports (`1W`). DMR shows CC, TS and TG, FM shows the bandwidth and tones |
| Live RSSI | The receiver's level now, with the 20-segment meter. While receiving it adds "Receiving 0:12": the time since this screen saw the squelch open. While transmitting the row is "On air TX", the TX timer and the time-out left |
| Last RX | Last station, its age, then **Last** (its own last level: the Link Quality collector, or that message's level at reception) and **Avg**, with a 10-segment meter of the last level. A value never measured shows `--`. A stale entry is dimmed, never called disconnected |
| TX | "Calling 4X1ABC" in the medium font replaces the last station |
| Messages | Newest message. A sent message's state is colored: green for a receipt, amber for queued or waiting, red for refused, failed or not sent, grey for delivery unknown. It adds ", attempt N" when it went on air more than once. A receipt never means the message was read |
| Banner | Navy, with an envelope icon at the end of a message's title. The KI-14 Hebrew text path is unchanged |
| Gateway | Role, with "not connected" in amber. Host, link state (connected, degraded, held, not connected), Host TX (ARMED in amber), receipts owner, channel, last station, RX/TX |
| PC | KISS session, Host TX, RX/TX, last activity |
| Hint row | Navy. The labels are the existing context hints |

Everything sits behind `CONFIG_M17LINK_RC21`. The other profiles compile the same home and banner code as before
(compared symbol by symbol for `m17link-preview` and `m17link-preview-reliable-roles`). Their images differ only in
the shared translation tables, which gained the new keys. Display only: the receiver, audio, TX, authorization,
timing and protocol are unchanged.

| Image | Flash | RAM | ui stack free (floor 608) |
|---|---|---|---|
| RC2.1 before the home redesign (e26a830) | 719,420 B | 178,536 B | 620 B |
| RC2.1 with the home redesign | 721,472 B (+2,052) | 178,544 B (+8) | 640 B (+20) |

The heap is unchanged. The 8 B of RAM are the RX timer and the strip flag. The UI stack gained 20 B because the
signal rows moved into their own non-inlined functions.

Tests: `make run-m17l-rc21-home` runs 19 checked scenes and 3 Hebrew renders. They cover idle; RX and its end, where
the last station keeps its own level while the live meter reads another; stale; TX and its end; a refused PTT, which
shows no TX; a missing level; waiting, receipt, unknown and refused; Gateway up, down and armed; PC; VFO; FM; and DMR.

### Deviations from the reference

- **No reference image** reached this session. The design follows the written brief.
- **Clock:** a time is shown only with a GPS fix, in UTC, on the zone line. The radio has no other valid time source.
- **Power:** the power level is the board's own word (`1W`), not H/M/L.
- **RSSI:** no S units, SNR or BER are shown, because none is measured. The RX time is measured by the screen, since
  the radio keeps no start time for a reception.
- **Reused lines:** the strip's icons and the hint labels are RadioFoundry's, recolored. During an M17 call
  RadioFoundry's own call lines stay at the bottom.
- **Hebrew channel names** use the medium font, because the large font has no Hebrew glyphs.
- **Other themes:** Light, Night and High contrast, and any chosen highlight color, keep their own strip colors.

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
