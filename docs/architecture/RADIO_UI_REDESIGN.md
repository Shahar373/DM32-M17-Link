# Radio UI redesign and standalone DATA ONLY (Phases 8.5 and 10)

Status: **research and proposal.** No firmware change in this phase. RadioFoundry's menu source (`core/ui/ui_menus.c`)
and uiSim live in the RadioFoundry work tree (`firmware/_work`, built by `firmware/scripts`), which is not checked
out in this session; the audit below is built from this repository's overlays and docs/ui-ux/FIRMWARE_UI.md and
must be completed against `ui_menus.c` before any change.

## 1. What exists (from overlays 0002/0006 and FIRMWARE_UI.md)

- Hub > Tools > row 0 "M17 host link": host connected/port, host TX state (off/asked/ARMED/never), counters.
- Under it (overlay 0006): Messages (inbox, read, compose, quick replies, sent with delivery state), Link test,
  Band scope (off at power-on in daily), Radio health, Stations, Settings.
- RadioFoundry's hub/tools/settings, PR 1593's 27 M17 screens (`m17_home`, RX, message screens).

Messages, the most frequent action, are **three levels deep** (Hub > Tools > M17 host link > Messages).

## 2. Classification method

For every `ui_menus.c` entry: KEEP / HIDE / REMOVE / MOVE / RENAME / MERGE / ADVANCED / UNSUPPORTED, with the reason
and the Kconfig symbol it depends on. Rules: never remove a feature that is compiled and works (FM, DMR, M17 stay);
hide entries whose feature is not compiled in the profile (`daily*` drops Tier III, P25, NXDN, APRS, repeaters,
hotspot, TLE — their menus must not show); move debug items under Settings > Advanced.

Known candidates from this repository's evidence (to confirm against `ui_menus.c`):

| Entry | Proposal | Reason |
|---|---|---|
| Tools > M17 host link > Messages | MOVE to top level "Messages" | most used, 3 levels deep |
| Tools > M17 host link (status page) | RENAME "Host connection", MOVE to Tools | it is a connection page |
| Trunking menus in `daily*` | HIDE (not compiled) | profile drops them |
| Band scope | KEEP under Tools, ADVANCED label "trial" | experimental |
| Radio health | KEEP under Tools | |
| Debug link / diagnostics | ADVANCED | not for daily use |

## 3. Proposed structure

```
1 Messages     Inbox · New · Quick replies · Sent / delivery
2 Contacts     List · Favourites · Recent stations (heard)
3 Radio        Channel · Frequency · Mode (FM/DMR/M17) · M17 settings → Communication mode
4 Tools        Link test · Link quality · Radio health · Band scope (trial) · Host connection
5 Settings     Display · Audio · Buttons/shortcuts · Network · Advanced
6 About        Firmware · Build · Hardware
```
Changes against the brief's draft: "Link quality" sits in Tools next to Link test (same data); "Communication
mode" lives under M17 settings, not as a separate Radio entry, so it is next to CAN and callsign.

Shortcuts: a programmable side key "Messages" (1 press), "Quick reply to last" (2 presses: key, OK). Home: long BACK.
Status bar: mode (FM/DMR/M17 + VOICE/V+D/DATA), unread count, link quality of the last heard station, battery,
"TX INHIBIT" in the warning colour whenever it is active.

## 4. Standalone DATA ONLY on the DM32 (Phase 8.5)

| Question | Proposal |
|---|---|
| Menu location | Radio > M17 settings > Communication mode: VOICE 3200 / VOICE+DATA 1600 / DATA ONLY |
| Persistence | one byte in the existing M17 settings record (codeplug/settings store), not the disabled app flash store |
| Main screen | mode tag "M17 DATA" in the status bar; channel line unchanged |
| Microphone | in DATA ONLY, PTT does **not** open the mic or start Codec2 encoding; the audio task stays idle (saves the C1a CPU budget) |
| PTT | PTT in DATA ONLY opens "Send what?" (quick replies / outbox); nothing is keyed until the user presses Send. Outside DATA ONLY PTT is unchanged |
| Active transfer | progress line "Sending 3/12" in the status bar; BACK does not cancel; dedicated "Cancel" softkey → ABORT |
| Queue | Outbox list with state (queued/sending/sent/delivered/failed), the existing Messenger states |
| Back to voice | the same menu, or a long press on the mode key; refused while a transfer is active |
| Without a PC | messages, quick replies, receipts and link test already run on the radio; DATA ONLY adds the mode and the "no mic" rule. Files need a PC (no on-radio file store) |
| Flash | menu entry + mode logic + status tag: estimate 1–2 KB |
| RAM | 1 B setting + state; outbox already exists. No new frame buffers (the 128 B ring exists) |
| Stack | UI task only, < 100 B more |
| Existing tasks | none added; the audio task gets *less* work in DATA ONLY |

Prerequisites: CR-001/002/005 (reliable streams), Q-1 (busy channel), and a uiSim prototype built in the RadioFoundry
tree (requires the firmware work tree; planned jointly with ChatGPT).
