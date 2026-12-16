<!-- SPDX-License-Identifier: MIT -->
# Phase 22B.1: local self-listen ("Audio Test") architecture

Evidence: **HOST** (C module built and tested on x86-64 and cross-compiled for C-SKY CK803S, never run on a radio),
**SIMULATION** (desktop simulator). Nothing here was flashed, transmitted or run on a DM-32UV.

## 1. What it is

A menu the operator opens on the radio to hear their own voice through the codec the radio uses, with no RF:

```
Audio Test
  Test microphone      live level of the encoder input, nothing stored, speaker muted
  Original playback    record a take, play it back uncoded (8-bit A-law)       needs >= 8,192 B of pool
  Codec2 3200          record a take encoded live with c2fx 3200, play it decoded
  Codec2 1600          record a take encoded live with c2x1600, play it decoded
  Audio levels         peak / RMS / clipped samples of the last take
  Audio diagnostics    pool, state size, capacity per test, engine, completed tests, last error
  Exit
```

Every test is **record, then play**. There is never a live microphone-to-speaker path on the radio (no feedback
howl, no accidental monitoring, nothing that resembles a repeater). The microphone is off while playing; the speaker
is muted while the microphone is open.

## 2. Independence from the transmit path

| Property | How it is guaranteed | Checked by |
|---|---|---|
| No transmission | The module has no PTT, radio, RF, modem or M17 call. Its only external symbols are `memset`, `memcpy` and the codec functions | `test_no_transmit_path_and_no_heap` (undefined-symbol list of the built object) |
| No heap | No `malloc`/`free`: the integrator lends one pool and the codec states | same test |
| Off by default | `M17L_AUDIO_DIAG` defaults to 0, and the file then compiles to nothing (0 B text/data/bss on x86 and C-SKY) | `test_switch_off_compiles_to_nothing`, `results/csky_adiag.txt` |
| No profile enables it | No `firmware/profiles/*` and no overlay sets the switch; no overlay in 1000–1009 exists | `test_no_firmware_profile_enables_the_switch` |
| Not wired into firmware | The candidate lives in `tools/audio-lab/native/adiag/`, not in `firmware/`. `build_profiles.sh` applies every `firmware/overlays/*.patch` to every profile, so adding an overlay file would change every profile: integration is a separate request (INTEGRATION_REQUESTS.md IR-22B-1) | review |

The diagnostic shares the codec **code** with the voice path, not its **state**: the integrator lends encoder and
decoder states that are not in use (the radio is idle, not in a call, when the menu is open). Entering the menu while
a call or a transmission is active must be refused by the integrator (IR-22B-1 lists the guard).

## 3. Data flow on the radio (proposed integration)

```
 mic ADC ──► existing TX chain (HPF 120 Hz + miclimit, gain step) ──► pcm[160] ─┐
            (unchanged: the diagnostic sees exactly what the encoder sees)      │  raw[160] for raw-peak only
                                                                                ▼
                                                m17l_adiag_mic_block(a, raw, pcm)   (audio task, 20 ms)
                                                   MONITOR: levels only
                                                   RECORDING: A-law, or c2fx_encode, or c2x1600_encode_half
                                                       into the pool
 UI task ──► record_start / record_stop / play_start / cancel / status  (keypad)
 audio task ─► process_step (COMPARE only: encode after recording, one block per call)
 audio task ─► m17l_adiag_play_block(a, out)  ──► existing speaker path (miclimit_play_block) ──► speaker
```

The 3200 and 1600 tests **encode while recording**, the same work and timing as transmitting, and **decode while
playing**, the same work as receiving. They therefore also exercise the codec under the real task's timing, which a
host test cannot.

## 4. States

```
 OFF ─init─► IDLE ─monitor_start─► MONITOR ─cancel─► IDLE
              │
              ├─record_start(kind)─► RECORDING ─stop / pool full / max time─► (PROCESSING) ─► READY
              │                          │ cancel                                  │ cancel   │ play_start
              │                          ▼                                          ▼          ▼
              │                         IDLE (take wiped)                          IDLE      PLAYING ─end / stop / cancel─► READY
              └─ any error ─► ERROR (NO_MEMORY, CODEC, EMPTY) ─record_start─► RECORDING
```

- `exit` wipes the pool (no voice remains in RAM after the menu closes).
- `cancel` while playing keeps the take; in any other state it wipes it.
- A wrong call in a state returns `STATE`/`ARG` and changes nothing (`test_invalid_calls_change_nothing`).

## 5. Test kinds and memory

| Kind | Stored per 20 ms | 10 s needs | Played as |
|---|---|---|---|
| `C3200` | 8 B (c2fx frame) | 4,008 B | c2fx decode + flush |
| `C1600` | 4 B (half of a 40 ms frame) | 2,008 B | c2x1600 decode_half + flush |
| `ORIGINAL` | 160 B (8-bit A-law) | 80,000 B; **1 s = 8,000 B** | A-law decode |
| `COMPARE` | 172 B (all three) | 86,016 B | any of the three |

The radio design uses a **6,144-byte pool** (the size of the existing `m17l_vmsg` prototype pool and within 25 % of
the daily profile's free RAM): 10 s for 3200 and 1600; "Original playback" reports *memory unavailable* in that
pool, because 6,144 B hold only 0.96 s of A-law. Figures and alternatives: [MEMORY_ANALYSIS.md](MEMORY_ANALYSIS.md).

Why record-then-play and why A-law for the original:

- Live loopback on a radio's own speaker next to its own microphone feeds back; record-then-play cannot.
- PCM16 would halve the original's duration again (16,000 B/s). A-law (G.711) is 8 bits, standard, table-free in the
  encoder, and good enough as a reference for a 2–4 kbit/s codec; it is clearly labelled "A-law" on screen.

## 6. Interfaces

C: [tools/audio-lab/native/adiag/m17l_adiag.h](../../tools/audio-lab/native/adiag/m17l_adiag.h) (all calls,
constants and the status struct). The host shim `adiag_host.c` (ABI 2) exposes the same calls to Python for tests and
the simulator; `audiolab/adiag.py` holds a Python model with identical behaviour (states, levels, warnings, capacity)
that uses the reference codec.

## 7. Rejected alternatives

| Alternative | Why not |
|---|---|
| Live mic→codec→speaker on the radio | Acoustic feedback; would sound like monitoring/repeating; not needed to judge quality |
| Recording PCM16 for "original" | 16 kB/s: 0.38 s in the radio pool |
| Encoding after recording (COMPARE) on the radio | Needs the PCM (or A-law) of the whole take first: 8.6 kB/s. Kept only for large pools (lean profile, desktop) |
| A new firmware overlay in 1000–1009 now | Every overlay applies to every profile (build_profiles.sh); the instruction is that diagnostics are off in daily, lean and integration builds. Reserved instead (IR-22B-1) |
| Heap-allocated buffers | No unbounded heap on the radio; a lent fixed pool is checked once at `init` |
