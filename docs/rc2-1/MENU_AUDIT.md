<!-- SPDX-License-Identifier: MIT -->
# RC2.1 menu audit (combined profile)

Source: the RC2 combined menus (`uiSimRole`) compared with RC2.1 (`uiSimRC21`). SIMULATION.

## Findings in RC2

| Finding | Entries |
|---|---|
| Duplicates | Chats, Link quality, Device role, Audio Test and Diagnostics were each reachable from the M17 screen and from Tools. |
| Deep paths | Location took 3 presses (OK 6 2 / OK 7 5). Link quality and Device role were under the M17 screen. |
| No diagnostics home | Device info, counters and radio diagnostics were in three different places. |
| Unsupported entries | None found in this profile. Entries whose switch is off (`CONFIG_CHANNEL_LIST`, `CONFIG_GPS_SKY`, `CONFIG_DIAG`) are compiled out of the new lists rather than shown dimmed. |

## RC2.1 tree

```
1 Radio           Zones (current zone/VFO) · Channels · Recent · DMR messages (unread) · M17
2 Messages        conversations ("N new")
3 Contacts
4 Location        GPS screen (Position page without GPS sky)
5 Link quality    stations heard, reported or sent to
6 Device role     current role as the value
7 Settings
8 Diagnostics     Device info · Radio and link counters · Audio Test · M17 Apps & Link · Radio diagnostics
9 Tools           unchanged; every RC2 path still works
```

The M17 screen keeps mode, quick replies, stations and the M17 settings. Its duplicate entries are hidden. FM
broadcast, aviation RX, analog, DMR, Host Link and networking keep the entries they had (under Radio, Settings or Tools).
PTT, TX inhibit, authorization and emergency are not menu-gated and are unchanged.

## Key presses from the home screen

| Task | RC2 | RC2.1 |
|---|---|---|
| Messages | 2 | 2 (OK 2) |
| Link quality | 3 | 2 |
| Device role | 3 | 2 |
| Diagnostics | 3 | 2 |
| Location | 3 | 2 |
| Quick replies | 3 | 4 (OK 1 5 2) |
| Zones | 2 | 3 |
| M17 mode | 3 | 4 |
| Recent, DMR messages | 2 | 3 |

The radio-mode entries got one press deeper; they are also on the side keys and the home screen. Every M17 task
stays within 1 to 3 presses except quick replies, which you usually open from a conversation (2 presses there).
