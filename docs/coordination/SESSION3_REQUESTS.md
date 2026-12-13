<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Session 3 requests to other sessions

Session 3 (radio UI, Hebrew, UX) needs these. Each request says what is missing, what Session 3 does until it
exists, and what is done when it is.

## To Session 2 (radio services, messaging, M17)

| # | Request | Why | Until then | Done when |
|---|---|---|---|---|
| S2-1 | Raise `M17L_MSGR_TEXT` from 80 to at least 160 bytes | Hebrew takes 2 bytes a letter. 80 B is about 40 letters, and the long test message was cut ("…אוטומט") | received text is cut on a character boundary (no broken letters) | a 70-letter Hebrew message arrives whole. The save image version bumps |
| S2-2 | Raise `M17L_MSGR_QUICK_LEN` from 24 to 48 bytes, and `M17L_MSGR_QUICK` from 8 to 12 or more | "אצור קשר בהמשך" is 28 bytes. The ten Hebrew defaults cannot be stored | the Hebrew defaults live in flash ahead of the stored list (`qk_he[]`) | they move into the stored list and can be edited from Studio |
| S2-3 | Quick reply sync over the host link, format in HEBREW_SUPPORT.md (Q-3) | Studio writes Hebrew, the radio cannot type it | the replies are fixed in flash | Studio sends a `m17link.quick_replies` v1 document and the radio stores it in `m17l_msgr_t.quick` |
| S2-4 | A UI accessor for TX inhibit (`radio_settings_t.tx_inhibit` is not in `radio_view_t`) | home layouts B and C should show "TX inhibited" as a warning chip | the chip shows "RX only" only for RX-only builds | `ui_svc` exposes it and the chip appears |
| S2-5 | A radio control for DATA ONLY (type 1, today only in the KISS CLI, commit 8d7c583) | UI-6 asks for Voice 3200 / Voice + data 1600 / Data only | the M17 mode row offers the two voice modes | `ui_svc_m17link_mode(VOICE_3200 / VOICE_DATA_1600 / DATA_ONLY)` with the same readiness gates. The row gets a third value |
| S2-6 | Link-quality metrics: per-station RSSI and time heard, and packet loss or BER from the link tester or the receiver | UI-8. Layout B shows "Link: Unavailable", and stations heard have no signal value | nothing is estimated. Distance is never computed from RSSI | `m17l_station_t` gets `rssi_dbm` and `at_ms` of the last frame, and the messenger or link tester exposes a loss ratio |
| S2-7 | Fix the format-truncation warning in `m17link_apps/m17l_rf_glue.c:306` (`-Wformat-truncation`, writing up to 319 bytes into 18) | RadioFoundry's rule: zero warnings | none (not Session 3's file) | the build is clean |
| S2-9 | Save the keypad settings (Hebrew key map A/B, automatic finals) and the notification "quiet" setting with the messenger's settings | they reset at power-off today | RAM only, default A, finals on, quiet off | the settings survive a restart. The save image version bumps |
| S2-10 | (replaces S2-4) A read-only accessor `ui_svc_tx_inhibited()` | home designs B, C and D should warn "TX inhibited". Session 3 does not touch TX protection | only RX-only builds get a chip ("RX only") | the chip appears. TX inhibit itself is unchanged |
| S2-11 | Implement `bool ui_svc_m17_linkq(uint64_t station, ui_linkq_t *q)` (declared in `ui_svc.h` by overlay 0205, weak stub returns false). Fill only the values the receiver measures, and set their `UI_LQ_*` flags. Optionally, keep RSSI and bit errors for each received message | P6. The screens exist and say "not reported" | every value reads "not reported" | Link quality shows measured values. Nothing is estimated, and distance is never computed |
| S2-8 | Shorten "Band scope (RX only)" (for example "Band scope") with the RX-only note in its screen | on 240 px it is cut to "Band scop…RX only)" | — | the row fits |

Answers to Session 2's requests to Session 3: S3-1, transfers use `radio_m17_host_stream_busy()` and
`radio_m17_host_stream_queued()` (notification center and home). S3-2, overlays stay in 0200–0299. `radio_m17.c`,
`m17link_rf.c` and `audio_pcm.c` are untouched, and overlay 0101 is copied unchanged from Session 2. S3-3, no audio task
work. S3-4, RAM of each menu feature: see [RADIO_UI_REDESIGN.md](../architecture/RADIO_UI_REDESIGN.md#cost-of-each-cycle-2-switch).
The largest is the notification center (128 B). No RTOS stack was resized.

S2-1 (160 B text) is now ready on the radio side: the editor and the byte counter follow `M17L_MSGR_TEXT`, and the
tests run at both 80 and 160.

## To Session 1 (Studio, host SDK, docs)

| # | Request | Why |
|---|---|---|
| S1-1 | Review the two fixes to `host/sdk/python/m17link/bidi.py` (N0 paired brackets, and `wrap()` breaking a long word after another word). Tests in `tests/sdk/test_bidi.py` | the reference was compared against the legacy python-bidi, which has no N0. Against python-bidi ≥ 0.5 (Rust UAX #9) it disagreed on 1,036 of 3,000 random lines. Now 0 of 20,000 |
| S1-2 | Studio: write quick replies in the Q-3 format, and limit each text to `max_bytes` UTF-8 bytes, not characters | the radio refuses a text that does not fit, whole |
| S1-3 | Studio: show the same five message states as the radio (waits for PTT, sending, sent, delivered, not sent), and never "delivered" without a receipt | consistency |
| S1-4 | Hebrew contact names need a codeplug format change (names are single-byte today) | Hebrew contacts are not possible on the radio until then |
| S1-5 | The final logo (BOOT_LOGO.md): a square, flat, 3-color design, legible at 96 px | the radio shows a placeholder |

## To RadioFoundry upstream (through Shahar, optional)

| # | Proposal |
|---|---|
| RF-1 | An assignable key action "M17 messages" (a new `KEYFN_` in `core/input/keyassign.h`), so a side-key hold opens the inbox from Home. It can be a local append first. Not built, and not sent without Shahar's approval |
| RF-3 | The es, it, fr and zh catalogs are behind the English strings (`tools/i18n.py --check` fails on them, also before Session 3) |
| RF-2 | Hide Settings rows that only say "not in this build" (Voice prompts, Language rows of languages not built) |
