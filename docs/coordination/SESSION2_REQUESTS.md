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

## To the project owner (hardware)

Run [NEXT_HARDWARE_TEST.md](../development/NEXT_HARDWARE_TEST.md) and send the files back. No RF is needed.
