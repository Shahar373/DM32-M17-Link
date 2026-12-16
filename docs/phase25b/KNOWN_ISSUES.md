<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: known issues

## Phase 25.1 issues taken on by this phase

| ID | Issue | Status in Phase 25B |
|---|---|---|
| KI-25.1-1 | Home E.3 "Last heard" read only the report table: wrong or "Nobody yet" after texts and calls | **Fixed** ([HOME_E3_FINAL.md](HOME_E3_FINAL.md)) |
| KI-25.1-2 | VFO row not aligned for RTL; received stream type not shown | **Fixed**; the type is shown in the heard row while receiving |
| KI-25.1-3 | Hebrew channel name cut at 8 letters | **Not a display defect**: the codeplug holds 16 bytes. Open, needs a codeplug change |
| KI-25.1-4 | Hebrew Everyone row lost the space after a Latin sender | **Fixed** (shared code: experimental +20 B) |
| KI-25.1-5 | Hebrew search result's ellipsis on the wrong side | **Fixed** (shared code) |

## Found in this phase

| ID | Severity | Where | Issue | Status |
|---|---|---|---|---|
| KI-25B-1 | Test harness | RadioFoundry simulator `sim_run` | A script longer than 1,023 characters was cut short without a message, so its last checks never ran. No existing Makefile script is that long. | **Fixed** in overlay 1200 (the whole script is copied). Report upstream. |
| KI-25B-2 | Test harness | RadioFoundry simulator `radio_req_channel_step` | Stepping the channel in an empty zone divided by zero (SIGFPE). The radio core guards this case; only the simulator's fake radio did not. | **Fixed** in overlay 1200. Report upstream. |
| KI-25B-3 | Low (undefined behavior, no visible effect) | `firmware/apps/m17l_vd.c` | `m17l_vd_set_status` passed NULL to `memcpy` for a status without text (0 bytes). Found by UBSan. | **Fixed**; no code-size change in any image |
| KI-25B-4 | Limitation | M17 mode | Data-only streams can be sent only by host software over the KISS link; the radio has no control for it | Open, by design: a radio control would be a new feature |
| KI-25B-5 | Limitation | Boot concept C | English labels only | Open, option only |
| KI-25B-6 | Process | CI | `m17link-preview` is not built by CI and has no stack-floor entry of its own | Integration request IR-1, IR-2 |
| KI-25B-7 | Limitation | Messenger | Favorites, drafts and the quick-reply order are lost at power off (no persistent storage yet) | Unchanged from Phase 19B |

## Not verified

Everything on a radio: display, keys, start-up time, stack use at run time, reception of real M17 signals, and the
codec switch on air. See [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md).
