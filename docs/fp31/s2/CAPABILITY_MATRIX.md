<!-- SPDX-License-Identifier: MIT -->
# Firmware capability compatibility matrix (CPS)

Source: S3 `cps_limits.json` v1 and `ENABLING.md` (`feature/fp31-firmware-experience`). **Read from firmware source; no
radio was asked.** "Write" is the future adapter: today nothing is written to a real radio.

| Setting | Class | Limit or values | CPS behaviour | Stored where |
|---|---|---|---|---|
| Channels | hardware | 1024 | error above | v2 codeplug |
| Zones | hardware | 68 | error above | v2 |
| M17 channels | settings area | 255; fewer if other settings use the area | error above 255 | v2 |
| Channels per zone | firmware format | 80; **16** with old zone records | error above 80; warning above 16; error above 16 when the device reports old records | v2 |
| Contacts + talkgroups | hardware, one table | 1024 together | error above | v2 |
| Channel, zone, contact name | firmware | 16 bytes; printable ASCII (the radio also stores 3-byte UTF-8, with no letters for it) | error (blocks write) | v2 |
| Hebrew device name | **unsupported** today | – | error; `utf8_names` in the limits turns it on for a firmware that stores it | – |
| Hebrew display name (alias) | offline only | 40 characters | shown beside the device name | `ext.alias` |
| Frequencies | hardware | TX 136-174, 400-480 MHz; 10 Hz step | error | v2 |
| M17 CAN | firmware | 0-15 | error | v2 (two records on the radio) |
| Power, legacy | offline format | Low / Mid / High | unchanged; **no mapping to the radio's levels** | v2 |
| Power level | hardware table | 5 positions; labels VHF …9W, UHF …8W as published | chosen separately; unknown values kept and warned. Radio bytes for levels 1-5: 1, 3, 6, 8, 10; 0 = default; **any byte above 10 is full power** | `ext.power_level` (local: no writer in this program yet) |
| Scan lists | **unsupported** by the radio | – | warning; kept | v2 |
| Link mode | firmware dependent | GET_INFO bits 5, 6, 16-19 | warning when the bit is missing or unread | `ext.link_mode` |
| Profiles, notes | offline only | – | – | `ext` |
| Keys a newer version adds under `ext.channels` | unknown | – | kept through load, backup, CSV import | `ext` |
| Unknown keys in a v2 channel | unknown | – | **refused** (schema v2; a newer schema needs a new version number) | – |

Not covered: radio name
(8 bytes, not part of the v2 codeplug), transmit time-out (not part of v2).
