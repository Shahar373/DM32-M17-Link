<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Radio UI redesign (Session 3)

What Session 3 changed on the DM32's screen, why, and how to turn each part on or off. Every change is an overlay on
RadioFoundry (numbers 0200–0299) behind its own `CONFIG_` switch. With all switches off, the image is RadioFoundry's
UI as before.

| Overlay | Switch | What it does | Profiles |
|---|---|---|---|
| 0200 | `CONFIG_M17LINK_HEBREW` | Hebrew in M17 messages, with bidi ([HEBREW_SUPPORT.md](HEBREW_SUPPORT.md)), and 10 Hebrew quick replies | daily, experimental |
| 0201 | `CONFIG_M17LINK_HOME` (0–3) | idle home layouts A, B and C | C in experimental |
| 0202 | `CONFIG_M17LINK_MENU` | M17 messages on the Hub, no dead-end Tools rows, clearer labels, message notices | daily, experimental |
| 0203 | `CONFIG_M17LINK_SPLASH` | the M17LINK start-up screen ([BOOT_LOGO.md](BOOT_LOGO.md)) | experimental |

Screenshots of every change, before and after: [ui-previews/session3/index.html](../development/ui-previews/session3/index.html)
(made by `tools/radio_ui/session3_gallery.sh`). The menu audit behind it:
[RADIO_MENU_AUDIT.md](../development/RADIO_MENU_AUDIT.md).

## Principles

- Common tasks take 1–3 actions from Home. Reading M17 messages takes OK 8, and a quick reply takes OK 8 Down OK
  and then a pick.
- Back always goes one level up. The menu walk checks this on every screen
  (`m17lMenuAudit --check`).
- A row that cannot do anything in this build is left out, not shown as a dead end.
- Nothing is invented. A value the radio does not have is left out or shown as "-".
- TX protections are unchanged: the TX authorization, TX inhibit, the host TX guard (Remote TX defaults to No), the
  readiness gates and PTT behavior. No change makes the radio transmit.
- RadioFoundry's FM, DMR and M17 functions all stay. Hiding applies only to rows whose feature the build leaves out.

## Menu structure (after 0202)

```
Home
└─ OK: Hub
   1 Contacts
   2 DMR messages            ("Messages" without the M17 row or with APRS)
   3 Recent
   4 Zones
   5 Channels
   6 Tools
      1 Scan   2 Position   6 Roaming   7 Diagnostics   8 APRS (position beacons)
      0 M17 apps & link
         Messages · Link test · Band scope (RX only) · Radio health · Remote TX · M17 mode
   7 Settings (12 groups, unchanged)
   8 M17 messages            (new: Write, Quick message, Sent, Stations heard, Sharing and receipts, inbox)
```

## Home screen (UI-3)

Three layouts for the quiet idle screen, below RadioFoundry's status strip. Calls, TX, refusals, monitor, scan,
hotspot and dual watch keep RadioFoundry's own screens.

| Layout | Shows | For |
|---|---|---|
| A, minimal | channel name large, frequency, one mode line | glance use, gloves |
| B, technical | label/value rows: RX, shift, mode, RSSI, battery, TX state, host, messages, heard, link | testing, field checks |
| C, balanced (**recommended**) | zone, channel large, frequency, chips (mode, M17 mode, warnings), last heard, messages | daily use |

Why C: it shows what an M17 operator needs next (who was heard, what is waiting) without B's density. It keeps the
channel readable at arm's length and costs 1,136 B of flash and no RAM. B shows "Link: Unavailable" because there is
no link-quality metric yet (see SESSION3_REQUESTS.md).

## Communication mode (UI-6)

The row Tools > M17 apps & link > M17 mode switches between **Voice 3200** (the default, unchanged) and **Voice +
data 1600** (experimental). It calls the existing `ui_svc_m17link_codec`, so every readiness gate stays in place.
**Data only** is not on the radio: type 1 DATA ONLY exists only in the KISS CLI. A radio control for it is requested
from Session 2, and it gets a third value in the same row when the service offers it.

## Message screens and states (UI-7)

The states are the messenger's own (`m17l_msg_state_t`). The UI shows only what the messenger recorded:

| State | Shown as | Meaning |
|---|---|---|
| QUEUED | waits for PTT | voice+data: goes with the next 1600 transmission |
| SENDING | sending | handed to the radio |
| SENT | sent | transmitted. **Not** proof of delivery |
| DELIVERED | delivered | the peer's receipt arrived |
| FAILED | not sent | refused or failed (Sent > Send again) |

The write screen's route row is "Deliver: Now, as data" or "With my next PTT". It was a second row named "Send".

## Link quality (UI-8)

What the radio has, and only that: the RSSI of the channel in dBm (radio view, shown in layout B and Radio health),
the host link state, RX/TX frame and packet counters, and link-test results (Tools > M17 apps & link > Link test,
which transmits only when the operator starts it). There is no per-station RSSI, no BER or packet-loss metric and
no distance. Distance is never estimated from RSSI. Those metrics are requested from Session 2. Until they exist,
layout B says "Link: Unavailable".

## Quick replies (UI-5)

The ten Hebrew defaults (התקבל, בדרך, הגעתי, הכול תקין, ממתין, חזור שנית, צור קשר, שלח מיקום, לא זמין, אצור קשר
בהמשך) come first, numbered 1–9 and 0, then the eight stored ones. They use the messenger's existing compose path
(`compose_open`). There is no second messaging engine. The Hebrew replies live in flash because a stored slot holds
24 bytes (see HEBREW_SUPPORT.md). The sync format proposal for Studio is in HEBREW_SUPPORT.md (Q-3).

## Notifications (UI-9)

See [RADIO_NOTIFICATIONS.md](RADIO_NOTIFICATIONS.md).

## Cost (m17link-daily, measured with csky-elf-gcc 14.2.0)

| Build | Flash | RAM | UI stack free |
|---|---|---|---|
| Before Session 3 | 659,616 B (73.20 %) | 181,616 B | 428 B |
| + Hebrew (0200) | 670,664 B | 182,208 B | 416 B |
| + menus and notices (0202), today's daily | 671,088 B (74.47 %) | 182,256 B (86.19 %) | 400 B |
| Same with the menus switch off | 670,712 B | — | — |
| + home C (0201) | +1,136 B | +0 | — |
| + start-up screen (0203) | −256 B | +0 | — |

Every task's stack fits in every build (`make stack-check`).
