<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: Audio Test architecture

Evidence: **HOST** (x86-64 builds and tests), **SIMULATION** (uiSim), **C-SKY BUILD** (csky-elf-gcc, linked images,
static stack analysis). Nothing ran on a radio.

## Layers

| Layer | File | Task | What it does |
|---|---|---|---|
| Screens | `firmware/rf_tree/core/m17link/m17link_atest_ui.c` | UI | Menu, run screen, statistics; keys; 100 ms refresh while running |
| Glue (owner) | `firmware/apps/m17l_atest.c` / `.h` | UI + audio | State machine, level meter, test signal, timing, telemetry; talks to the radio only through `m17l_atest_ops_t` |
| Engine | `tools/audio-lab/native/adiag/m17l_adiag.c` / `.h` (Phase 22B, extended) | audio (READY..PLAYING), UI otherwise | Recording pool, A-law / PCM16 / Codec 2 takes, playback, levels and warnings |
| Voice path hook | `core/m17/m17Voice.c` (overlay 1300) | radio + audio | `CODEC_DIAG` lock, local route of the PCM block, refusals and preemption |
| Codec memory | `core/radio/radio_m17.c` (overlay 1300) | - | `radio_m17_atest_codec()` lends the existing static codec workspace (no new codec RAM) |
| Mic route | `hal/hal_audio.h` `mic_local`, `boards/dm32/radio_dm32.c` (overlay 1300) | radio | Routes the microphone to the codec path without keying (DM32: PTB14 = 0). **Not checked on a radio (H-22C-2).** |

`firmware/scripts/sync_tree.sh` copies the engine and the glue into `m17link_apps/` of the RadioFoundry tree, and the
screens and the simulator stand-in come from `firmware/rf_tree`. Overlay `1300-m17link-audio-test.patch` holds the
tree edits (config switch, voice-path hook, HAL hook, menu row, screen ids, Hebrew catalog, host tests).

## Data flow

```
 key (UI task) ──> m17l_atest_meter/record/play ──> ops.acquire ──> m17VoiceDiagRequest
                                                                    │ radio task: diag_poll()
                                                                    │   refuse: TX held, call, stream busy, no session
                                                                    │   else: claim CODEC_DIAG, mic_local(true), stream_start
 audio task, every 20 ms: m17VoiceAudioBlock ── diag_on ──> diag_block(mic, spk)
     mic ─> HPF 120 Hz ─> miclimit (production gain and ceiling) ─> m17l_atest_block(raw, pcm, spk)
                                                                        │ METER: levels only
                                                                        │ RECORDING: engine (A-law / PCM16 / encode)
                                                                        │ PLAYING: engine decode ─> spk
     spk ─> voice_speaker() (beeps are still mixed in) ─> speaker
 nothing is encoded for the air, queued for TX or sent: the TX branch is not taken while diag_on
```

The diagnostic branch replaces the TX/RX branch of the voice block for the duration of an action. It feeds the speaker
only. The test (`test_overlay_never_encodes_for_the_air_in_the_diagnostic_route`) checks that the branch calls no
`tx_block`, encoder, engine or queue.

## Exclusive ownership

An action starts only when the radio task grants all of these at once. If any one is refused, the action ends in an
error, never in a partial start:

1. the codec lock (`CODEC_DIAG`; refused while a call, a transmission or the bench test holds it),
2. the audio stream (refused while it streams for anything else),
3. the microphone route, when the source is the microphone (refused without a `mic_local` hook: `NO_MIC`).

PTT (`m17VoiceTxStart`), the end of the session (`m17VoiceEnd`) and a received stream preempt a running action at once:
the radio task stops the stream, drops the mic route, releases the codec and records `PREEMPTED`.

## Configuration

| Switch | Values | Default |
|---|---|---|
| `CONFIG_M17LINK_AUDIO_TEST` | 0 off, 1 level meter, 2 recording, 3 full (3200 and 1600) | **0** (no profile turns it on) |
| `CONFIG_M17LINK_AUDIO_TEST_POOL` | 1024..65536 bytes, a multiple of 8 (levels 2 and 3) | 8192 |

The switch needs `CONFIG_M17LINK_APPS`, `CONFIG_M17_VOICE` and `CONFIG_M17_STATIC_CODEC`, and `config/features.mk`
stops the build with a message otherwise. Example:

```sh
make BOARD=dm32 $(firmware/scripts/build_profiles.sh --vars m17link-lean) CONFIG_M17LINK_AUDIO_TEST=3 BUILD=build/at3
```
