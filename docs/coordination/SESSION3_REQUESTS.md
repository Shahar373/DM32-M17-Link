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
| S2-8 | Shorten "Band scope (RX only)" (for example "Band scope") with the RX-only note in its screen | on 240 px it is cut to "Band scop…RX only)" | — | the row fits |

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
| RF-1 | An assignable key action "M17 messages" (a new `ACT_`), so a side-key hold opens the inbox from Home |
| RF-2 | Hide Settings rows that only say "not in this build" (Voice prompts, Language rows of languages not built) |
