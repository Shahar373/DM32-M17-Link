<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: Audio Test state machine

Source: `firmware/apps/m17l_atest.c`. Evidence: **HOST** (unit tests, 1000 cycles, random-operation fuzz with
invariants after every 20 ms step).

## States

| State | Who owns the engine | Resources held | Left by |
|---|---|---|---|
| DISABLED | - | none | `enter` |
| IDLE | UI | none | an action, `leave` |
| ACQUIRING | UI | requested | first audio block (READY); refusal or 1.5 s without a block (STOPPING + error) |
| READY | audio | all | the action begins in the same block (METER, RECORDING, PLAYING) |
| METER | audio | all | OK or Back (STOPPING); preemption (STOPPING + PREEMPTED) |
| RECORDING | audio | all | OK (PROCESSING or STOPPING); pool full or 10 s (PROCESSING); preemption (take discarded) |
| PROCESSING | audio | all | encoder look-ahead flushed (STOPPING) |
| PLAYING | audio | all | end of the take, OK or Back (STOPPING); preemption |
| STOPPING | UI | being given back | the integrator reports nothing held (IDLE, RECORDED or ERROR) |
| RECORDED | UI | none | play, record, clear, `leave` |
| ERROR | UI | none | any new action, `cancel` |

## Transitions on every exit path

| Event | From | To | Effect |
|---|---|---|---|
| OK (stop) | METER, RECORDING, PLAYING | STOPPING | stop flag; the audio task moves the state in its next block |
| Back (cancel) | any running state | STOPPING | a recording in progress is discarded, a finished take is kept |
| Leave the screen | any | DISABLED | resources released first, then the pool is wiped (`m17l_adiag_exit`) |
| PTT, call, session end | ACQUIRING..PLAYING | STOPPING, err PREEMPTED | the radio task stops the stream and the route before anything else |
| Refusal at acquire | IDLE, RECORDED | ERROR (BUSY, NO_SESSION, NO_MIC) | nothing was held |
| No audio block for 1.5 s | ACQUIRING | STOPPING, err TIMEOUT | |
| Pool too small for 1 s of the mode | IDLE, RECORDED | ERROR, NO_MEMORY | nothing was held |
| Recording under 0.3 s | RECORDING | STOPPING, err EMPTY | nothing kept |
| Codec memory missing (level 3) | RECORDING of a codec mode | STOPPING, err CODEC | |

## Invariants (checked by the fuzz after every step)

- The speaker never sounds while the microphone route is on: recording and playback never overlap.
- `pool_used <= pool_bytes`; `rec_ms <= cap_ms`.
- In IDLE, RECORDED and ERROR nothing is routed.
- After `cancel` and `leave`: every acquire has its release, nothing is active, the state is DISABLED and no take
  remains.

## Concurrency

The UI task is below the audio task on the radio. The UI writes only the stop flag while the audio task owns the
engine, and it reads the screen values through a seqlock (`m17l_atest_view`). `ops.release` stores `diag_route = false`,
and the audio task reads it before every block, so no block call follows the release. The stream, the codec and the
mic route are handed back by the radio task at its next poll, and STOPPING waits for that.
