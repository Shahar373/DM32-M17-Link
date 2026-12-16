# Audio Test integration on the M17 screen (SOURCE REVIEW, HOST, SIMULATION)

## Where it is

M17 screen (Hub 8), row 8 **Audio Test** (`SCR_M17A_ATEST`); row 9 **Device info**. Both rows exist only when the
module is linked (`mm_built()`: `CONFIG_M17LINK_AUDIO_TEST != 0`, `M17L_DEVDIAG_MENU_ROW`), so a build without a
module has no dead row (configurations A, B, C, F in the simulator and the build matrix). The duplicate Audio Test row
in Tools > M17 Apps & Link is not listed when the Preview menu is on (overlay 1500).

Exact key sequences: [gallery/NAVIGATION_MAP.md](gallery/NAVIGATION_MAP.md).

## Behaviour checked (tests/preview/test_rc1_sim.py, `make run-m17l-rc1`, EN and HE)

| Case | Keys | Checked |
|---|---|---|
| rows | OK 8 | Chats … Messages, Audio Test, Device info listed |
| scroll | OK 8, Down ×8 / Up | focus reaches Device info, then Audio Test |
| entry / Back | OK 8 8, Back ×3 | M17 screen, then Hub, then home; depth 0 |
| held Back | OK 8 8, OK, held Back | home from the running meter |
| meter | OK 8 8, OK … OK | Measuring → Idle |
| record original / 3200 / 1600 | Down ×1/2/3, OK | the run screen, "ready" |
| playback | after recording: Back, Down ×2, OK | Playing → Playback |
| PTT | PTT during a recording | "Stopped", memory "0 / 8192": the recording is wiped; the transmission is the radio's normal one (tx counted = PTT presses) |
| leaving wipes | Back Back, OK | the recording is gone |
| statistics | | shown |
| no duplicate | OK 8 7 | M17 Apps & Link has no Audio Test row |
| Phase 25B rows kept | | Chats, Mode, Quick, Stations, Link quality, Messages, Apps |
| Device info during the meter | | opens, Back returns |
| theme | dark and light, EN and HE | Audio Test and Device info open and close in each (pictures: gallery, 48 frames) |
| repeat | 100 × open/close | depth 0 after every cycle (leaks: the ASan stability campaigns) |

Every case ends with: host link never armed, no host transmission queued, messenger sent nothing, Remote TX off, and the
radio's transmissions equal to the script's PTT presses.

## The contract (§9)

- `ui_m17a_atest_kv` exports the 22 `atest.*` keys (version, level, state, mode, play, source, last_error, pool_bytes,
  pool_used, codec_last_us, codec_max_us, codec_avg_us, saturated, out_clipped, underruns, overruns, blocks, sessions,
  cycles, errors, rec_ms, cap_ms) to the diagnostics' section 53. `tests/device_diagnostics/c/run.sh` with
  `M17L_ATEST_SRC=firmware/apps` builds the real `m17l_atest.c` against the section-53 formatter: 22 keys, 453 B.
- Guards: section 53 is compiled only with DEVDIAG ≥ 2 and AUDIO_TEST ≥ 1 (configuration F has no section 53, E has).
- No RF TX from the audio path: the diag route replaces `tx_block` with `diag_fn`; PTT preempts the test through
  `m17VoiceTxStart`, which stops the route first. A host test checks the glue reaches no radio, heap, file or network
  function at levels 1–3.
- Resources: the pool is static (8192 B .bss) and wiped on leave; the codec state is shared with voice and released on
  stop; nothing is stored.

## Long Hebrew labels

"בדיקת שמע" and "מידע על המכשיר" fit the 240 px list (gallery he-*-m17-rows). The run screen's body lines are
left-aligned in Hebrew (pre-existing Phase 22C layout; KNOWN_ISSUES K6).
