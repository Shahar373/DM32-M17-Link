<!-- SPDX-License-Identifier: MIT -->
# Session 2 requests to the other sessions

## To Session 1 (desktop, SDK, simulator)

| # | Request | Why |
|---|---|---|
| S1-1 | Read GET_STATUS extension v2 bytes 12..16 (`last_result`, `result_seq`, `queued`, `capacity`, `valid`) as well as 0..11. Your `parse_status` already accepts the longer answer | Completion (CR-005) is only reliable with `result_seq` |
| S1-2 | Treat a field as unknown when `valid` lacks its bit, or when it holds 0xFF / 0xFFFFFFFF | The RX-only image does not fill every field |
| S1-3 | After an EOS frame, wait for `on_air` = 0 and a new `result_seq` before the next stream | The firmware now refuses an early one with 7 (still on air) |
| S1-4 | Default DATA ONLY `--can` to the radio's `channel_can` (GET_INFO extension) | Any other CAN is refused by the radio (code 10) |
| S1-5 | Simulator: accept arming while TX inhibit is on, then refuse each TX with 2 (what the firmware does), or document the difference | Simulation should match the firmware |
| S1-6 | Simulator: model the firmware watchdog resolution (80-100 ms) when testing pacing | The firmware polls every 20 ms |
| S1-7 | Label every status view built from these fields with its source ("radio reports" vs "not reported") | No invented metrics |

## To Session 3 (radio menus)

| # | Request | Why |
|---|---|---|
| S3-1 | If a menu shows host-link state, use `radio_m17_host_stream_busy()` and `radio_m17_host_stream_queued()` (overlay 0101); do not add another mechanism | One way to do a thing |
| S3-2 | Keep overlays in 0200-0299; tell Session 2 before touching `radio_m17.c`, `m17link_rf.c` or `audio_pcm.c` | Those carry Session 2 diffs |
| S3-3 | No new work on the audio task or at priority 5 or above | The 1600 decode budget is the open problem |
| S3-4 | Report the RAM cost of each menu (`build_profiles.sh` prints it); the daily profile is at 85.90 % | Memory audit |

## Cycle 2 additions

| # | To | Request | Why |
|---|---|---|---|
| S3-C2-1 | Session 3 | Compose limit and the "too long" toast must use `M17L_MSGR_TEXT` (the toast says "80 bytes") | 160 in `m17link-msg-long` |
| S3-C2-2 | Session 3 | Drop your copy of `m17l_msgr_quick_defaults` (same function exists in Session 2's `m17l_msgr.c`; yours reads past the 8 built-ins when `M17L_MSGR_QUICK` is 12) | merge conflict, out-of-bounds read |
| S3-C2-3 | Session 3 | Mark `M17L_MSG_F_CUT` ("cut") and `M17L_MSG_F_LONG` ("no receipt") in the message list | the operator must know |
| S3-C2-4 | Session 3 | Link quality on screens only through `ui_svc_m17_linkq`; label corrected bits as "corrected bits", never BER; `bits` counts 272 payload bits per frame (LICH bits are not in it) | no invented metrics |
| S3-C2-5 | Session 3 | Watch UI stack: 340 B free combined with msg-long | stack margin |
| S1-C2-1 | Session 1 | Use `tests/fixtures/tnc_status_fixtures.json` in the decoder tests | one source of truth |
| S1-C2-2 | Session 1 | Store quick replies as `m17link.quick_replies` v1 JSON; convert with `tools/quick_replies.py` | one format |
| D-1 | ChatGPT | Decide: long texts (81-160 B) go as plain SMS without a receipt, or are refused | receipts need the 80 B VD wire limit |
| D-2 | ChatGPT | Decide the quick-reply transport (`QR_GET`/`QR_SET` proposal) before Session 2 builds it | no wire change without a decision |
| D-3 | ChatGPT | `m17link-msg-long` stays out of daily until hardware stack readings exist | +2.1 KB RAM, UI stack 340 B |

## To the project owner (hardware)

Run [NEXT_HARDWARE_TEST.md](../development/NEXT_HARDWARE_TEST.md) and send the files back. No RF is needed. Section
3.0 gives one command (`tools/diagnostics/hw_collect.py collect --port COM4 ...`) that runs every read-only bench and
writes a folder to send back.
