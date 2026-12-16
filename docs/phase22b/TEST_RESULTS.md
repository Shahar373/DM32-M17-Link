<!-- SPDX-License-Identifier: MIT -->
# Phase 22B test results

All results **HOST** (x86-64 Linux container, Python 3, Chromium headless for the page checks) unless marked
CSKY-BUILD. Nothing ran on a radio. Branch `feature/audio-loopback`, based on `develop` @ 9aab6e6.

## 1. Suites

| Command | Result |
|---|---|
| `python -m pytest -q tests/audio-lab` before this phase (baseline) | 134 passed |
| `AUDIOLAB_REQUIRE_FULL=1 python -m pytest -q -p no:cacheprovider tests/audio-lab` (CI's full mode: a skip is a failure) | **207 passed, 0 skipped** (134 Phase 22A + 54 `test_phase22b_adiag.py` + 19 `test_phase22b_lab.py`) |
| Same, with the RadioFoundry tree and `librfdsp_ref` hidden (what CI has) | 73 Phase 22B tests passed, 0 skipped |
| `python -m audiolab selftest --require-full` | 13/13 passed, mode FULL (reference, system, radio-fx, ref-pinned) |
| Golden regression vectors (inside the self-test) | all pass: reference/system/radio-fx/ref-pinned × 3200/1600, c2fx first frame (no vector changed) |
| `tools/audio-lab/build_native.sh` (gcc, `-Wall -Wextra`) | builds `libaudiolab_native`, `libadiag_native`, `librfdsp_ref`; no warnings |
| valgrind on the C module (`research/audio-lab/phase22b/valgrind_adiag.c`): 3 × all four kinds, monitor, cancel, exit | 0 errors, no leaks |
| `bash research/audio-lab/phase22b/csky_adiag.sh` (CSKY-BUILD) | text 2,864 B (−Os), data/bss 0; switch off 0/0/0; stack figures in MEMORY_ANALYSIS §4 |
| Headless Chromium on `/selflisten` | full 3200 take (record, stop, play), language switch, memory/codec/silence/cancel paths: correct states, no page errors |
| Headless Chromium on the listening test from `file://` | rating gate, two trials, results table, CSV download, audio loads; **no non-file request** made by the page |

## 2. What the new tests cover (task list → test)

| Requirement | Test(s) |
|---|---|
| C module equals the lab's radio-fx path | `test_native_matches_lab_radio_fx_path`, `test_native_direct_equals_lab_radio_fx[3200/1600]` |
| C and Python model agree (states, levels, warnings, capacity) | `test_native_and_python_models_agree_on_everything_but_codec_audio`, `test_pool_arithmetic`, `test_c_helpers_equal_python_exhaustively` (A-law and dB over all inputs) |
| Mic chain port bit-exact | `test_mic_chain_port_is_bit_exact` (golden file; C reference when built) |
| Memory unavailable | `test_memory_unavailable[None/0/100/<1 s]`, `test_simulator_errors` |
| Codec init failure / failure during processing | `test_codec_unavailable`, `test_codec_failure_at_processing_python` |
| Empty recording, silence, clipping, full pool | `test_empty_recording`, `test_silence_and_clipping_warnings`, `test_full_pool_stops_recording` |
| Invalid input / calls | `test_invalid_calls_change_nothing`, `test_simulator_rejects_bad_input` |
| Cancel in every state, cleanup | `test_cancel_in_every_state_and_wipe`, `test_simulator_empty_silence_cancel_and_views` |
| Repeated entry/exit and cycles, leaks | `test_repeated_cycles_no_growth` (40 cycles, < 64 KiB), `test_native_no_rss_growth` (300 takes, < 4 MiB), valgrind |
| Monitor stores nothing | `test_monitor_levels_only_and_nothing_stored` |
| No transmit path, no heap | `test_no_transmit_path_and_no_heap` (undefined symbols of the object ⊆ memset/memcpy/codec), source word scan |
| Off by default, not in any profile, no 10xx overlay | `test_switch_off_compiles_to_nothing`, `test_no_firmware_profile_enables_the_switch` |
| Offline / no device access | `test_python_model_has_no_device_access`, `test_simulator_module_has_no_device_or_network_code` (AST), conftest socket guard, `test_static_assets_are_offline` (covers the new page), `test_listening_test_build_is_blinded_and_offline` |
| Server API (local only, origin check) | `test_server_selflisten_flow` |
| Renderer | `test_render_every_screen_or_report_missing_fonts`, `test_strings_complete_in_both_languages`, `test_bidi_visual_order` |
| Gallery comes from the engine | `test_gallery_scenarios_come_from_the_engine`, `test_committed_gallery_is_consistent` |

## 3. Not run

- Other components' suites (gateway, home_station, station_map, system): this phase changed no file they use.
- Firmware build matrix and reproducibility build: no firmware file changed.
- Windows: the new `.bat` files were not executed (no Windows host here); they follow the existing launchers' pattern
  (CRLF, `%~dp0`, `.venv` check, `M17_NOPAUSE`). CI's `windows-labs` job will run its existing launcher checks.
