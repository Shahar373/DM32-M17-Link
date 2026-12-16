<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: integration requests

For the integration session (Session 1 owns the Preview profile, the main menu, Home and Messenger; Session 3 owns
general diagnostics). Nothing here changes a profile default.

| ID | To | Request |
|---|---|---|
| IR-22C-1 | Session 1 (Preview profile) | To include the Audio Test in a Preview build, add `CONFIG_M17LINK_AUDIO_TEST=3` (or 1 for the meter only) to that profile's variables in `firmware/scripts/build_profiles.sh`. Keep the default 0 for Daily, Lean and Integration. Cost: [MEMORY_REPORT.md](MEMORY_REPORT.md). |
| IR-22C-2 | Session 1 (menu) | The row is `ML_ROW_ATEST` in the M17 Apps & Link list (`core/ui/ui_menus.c`, appended after `ML_ROW_HEALTH` and counted in `ml_rows[]`). To move it, push `SCR_M17A_ATEST` from the new place. The screens need nothing else. `ui_m17a_atest_tick()` must keep running from `ui_m17link_tick`. |
| IR-22C-3 | Session 3 (diagnostics) | Read-only telemetry: declare `void ui_m17a_atest_kv(void (*kv)(void *ctx, const char *key, const char *value), void *ctx);` (defined in `m17link_atest_ui.c` under `CONFIG_M17LINK_AUDIO_TEST`) and call it under the same guard. It yields 22 `atest.*` keys (below). The binary form is `m17l_atest_tlm_t`, version 1, 64 B. |
| IR-22C-4 | Codec owner (c2x1600) | Make the 1600 encoder emit its silence frame (`000000002575ddf2`) as frame 0 instead of all zero. This changes the 1600 golden vectors, so it is the owner's decision. The Audio Test needs it only for its option. |
| IR-22C-5 | Hardware owner | Run [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md), H-22C-1 and H-22C-2 first. |
| IR-22C-6 | Integration | After overlays 0001..1300 apply, run `make -C tests/host run-m17l-atest` and `m17VoiceAtestTest` (both in the default `run`). |

## Telemetry keys (`atest.*`)

`version level state mode play source last_error pool_bytes pool_used codec_last_us codec_max_us codec_avg_us
saturated out_clipped underruns overruns blocks sessions cycles errors rec_ms cap_ms`

Values are decimal, except `state`, `last_error`, `mode`, `play` and `source`, which are names (for example
`state = recorded`, `last_error = preempted`, `source = test_signal`). `pool_*`, `rec_ms` and `cap_ms` describe the
current take, and the other numbers are counters since boot. Nothing in them is audio.
