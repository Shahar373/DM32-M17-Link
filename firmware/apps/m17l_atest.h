/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/*
 * M17Link Audio Test (Phase 22C): the radio-side owner of the local audio self-test. It sits between the radio's UI,
 * its audio path and the Phase 22B diagnostic engine (m17l_adiag), and adds what the engine leaves to an integrator:
 * the acquisition and release of the audio resources, the task ownership rules, a microphone level meter, a built-in
 * synthetic test signal, timing and the read-only telemetry. Host-testable: no RTOS call and no board header; the
 * radio's part comes in through m17l_atest_ops_t (firmware overlay 1300, core/m17/m17Voice.c and core/radio).
 *
 * Compile-time switch: M17L_ATEST_LEVEL (the firmware sets it from CONFIG_M17LINK_AUDIO_TEST):
 *   0  off: this file and m17l_atest.c compile to nothing
 *   1  level meter only: microphone or test-signal levels; no recording pool, no codec, no engine
 *   2  recording: adds a RAM-only recording pool and the uncoded takes (A-law, 16-bit PCM where the pool allows)
 *   3  full: adds Codec 2 3200 and 1600 takes, the start-up click option and the statistics of the codecs
 *
 * Safety, by construction (the host tests check the object file):
 *   - No transmission. Nothing here calls a radio, PTT, modem or packet function: the only external symbols are
 *     memset/memcpy, the engine's and the codecs' functions, and the ops the integrator supplies.
 *   - Every action needs an explicit call from the UI (a key press); nothing starts by itself, and nothing is stored
 *     beyond RAM. Leaving wipes the pool.
 *   - Recording and playback never overlap: one action at a time, and the speaker is silent unless PLAYING.
 *   - Resources are held only between an action's start and its end (ACQUIRING .. STOPPING); a refusal of any of
 *     them is an error state, never a partial start.
 *
 * Task ownership (a single-core RTOS where the audio task outranks the UI task, as on the radio):
 *   - The UI task calls every function but m17l_atest_block.
 *   - The audio task calls m17l_atest_block, one 20 ms block at a time, only while the integrator routes the audio
 *     stream here (after ops.acquire and until ops.release returns).
 *   - The engine and the pool belong to the audio task in the states READY .. PLAYING, and to the UI task in every
 *     other state. The UI asks the audio task to stop through a flag; the audio task moves to STOPPING itself.
 */
#ifndef M17L_ATEST_H
#define M17L_ATEST_H

#include <stdbool.h>
#include <stdint.h>

#ifndef M17L_ATEST_LEVEL
#define M17L_ATEST_LEVEL 0
#endif

#if M17L_ATEST_LEVEL

#if M17L_ATEST_LEVEL >= 2
#ifndef M17L_AUDIO_DIAG
#define M17L_AUDIO_DIAG 1
#endif
#if !M17L_AUDIO_DIAG
#error "M17L_ATEST_LEVEL 2 and 3 need the diagnostic engine (M17L_AUDIO_DIAG=1)"
#endif
#include "m17l_adiag.h"
#ifndef M17L_ATEST_POOL
#define M17L_ATEST_POOL 8192u          /* recording pool, bytes (RAM only; wiped on leave) */
#endif
#if M17L_ATEST_POOL < 1024u || M17L_ATEST_POOL > 65536u || (M17L_ATEST_POOL % 8u) != 0
#error "M17L_ATEST_POOL: 1024 .. 65536 bytes, a multiple of 8"
#endif
#else
#define M17L_ATEST_POOL 0u
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_ATEST_BLOCK 160u           /* 20 ms at 8 kHz, the audio task's block */
#define M17L_ATEST_ACQUIRE_MS 1500u     /* no audio block this long after acquire: E_TIMEOUT */
#define M17L_ATEST_CLIP 32000           /* |sample| at or above: clipped (as the engine) */
#define M17L_ATEST_SAT_DB10 (-10)       /* a block peak at or above -1.0 dBFS: saturation warning */
#define M17L_ATEST_HOT_DB10 (-60)       /* a block peak at or above -6.0 dBFS: "high" on the meter */

typedef enum {
    M17L_AT_DISABLED = 0,   /* not entered: nothing held, no data */
    M17L_AT_IDLE,           /* entered, nothing held, no recording */
    M17L_AT_ACQUIRING,      /* waiting for the codec, the audio stream and (for the microphone) its route */
    M17L_AT_READY,          /* resources held, the first block has come; the action starts in this block */
    M17L_AT_METER,          /* level meter */
    M17L_AT_RECORDING,
    M17L_AT_PROCESSING,     /* codec takes: flushing the encoder's look-ahead after the recording */
    M17L_AT_RECORDED,       /* a recording is kept in RAM, nothing held */
    M17L_AT_PLAYING,
    M17L_AT_STOPPING,       /* the action is over; waiting for the integrator to give the resources back */
    M17L_AT_ERROR           /* see err; any new action or m17l_atest_cancel leaves it */
} m17l_atest_state_t;
#define M17L_AT_STATE_COUNT 11u

typedef enum {
    M17L_AT_E_NONE = 0,
    M17L_AT_E_BUSY,         /* the audio path is in use (a call, a transmission, a beep or another owner) */
    M17L_AT_E_NO_SESSION,   /* no M17 voice session: the radio is not on an M17 channel */
    M17L_AT_E_NO_MIC,       /* this radio has no local microphone route (use the test signal) */
    M17L_AT_E_NO_MEMORY,    /* the pool cannot hold this kind of recording (1 s at least) */
    M17L_AT_E_CODEC,        /* the codec memory is not available */
    M17L_AT_E_EMPTY,        /* the recording was shorter than 0.3 s */
    M17L_AT_E_TIMEOUT,      /* the audio stream never delivered a block */
    M17L_AT_E_PREEMPTED,    /* stopped: PTT, a received call or a mode change took the audio path */
    M17L_AT_E_STATE,        /* not allowed now (nothing changed) */
    M17L_AT_E_ARG,
    M17L_AT_E_DISABLED      /* not in this build (M17L_ATEST_LEVEL) */
} m17l_atest_err_t;
#define M17L_AT_E_COUNT 12u

typedef enum { M17L_AT_SRC_MIC = 0, M17L_AT_SRC_TEST = 1 } m17l_atest_source_t;
typedef enum { M17L_AT_ACT_NONE = 0, M17L_AT_ACT_METER, M17L_AT_ACT_RECORD, M17L_AT_ACT_PLAY } m17l_atest_action_t;

/* Recording modes, as m17l_adiag_kind_t where the engine exists */
#define M17L_AT_KIND_ALAW 1u
#define M17L_AT_KIND_C3200 2u
#define M17L_AT_KIND_C1600 3u
#define M17L_AT_KIND_PCM16 4u
#define M17L_AT_KIND_NONE 0xFFu
#define M17L_AT_OPT_SKIP_FIRST 0x01u    /* play: the 1600 start-up placeholder frame as silence (M17L_ADIAG_PF_*) */
#define M17L_AT_OPT_NEUTRAL_FIRST 0x02u /* play: it decoded as the encoder's silence frame (the Audio Test's fix) */

/* What the integrator provides. Every call is made from the UI task. */
typedef struct {
    /* Ask for the audio path: the codec memory, the audio stream routed to m17l_atest_block, and the microphone
     * route when mic is true. Returns 0 when the request is under way, or a negative m17l_atest_err_t when it is
     * refused at once (E_BUSY, E_NO_SESSION, E_NO_MIC). The first m17l_atest_block call says it is granted. */
    int (*acquire)(void *ctx, bool mic);
    /* Give it all back. After this returns the audio task does not call m17l_atest_block again; the stream, the
     * codec and the microphone route may be released later (active() tells). Idempotent. */
    void (*release)(void *ctx);
    /* The integrator still holds something for the test (the stream, the codec or the route) */
    bool (*active)(void *ctx);
    /* 0, or a negative m17l_atest_err_t when the request was refused or taken away after acquire (E_BUSY,
     * E_PREEMPTED). Cleared by the next acquire */
    int (*refused)(void *ctx);
    uint32_t (*now_ms)(void *ctx);
    /* Optional (NULL: not measured): a microsecond clock for the codec timing, read in the audio task */
    uint32_t (*now_us)(void *ctx);
    /* Optional: the audio stream's late and dropped block counters since boot (underruns, overruns) */
    void (*stream_counts)(void *ctx, uint32_t *late, uint32_t *dropped);
    /* Codec memory for level 3 (borrowed while the test holds the codec); NULL members: no codec */
#if M17L_ATEST_LEVEL >= 2
    m17l_adiag_codec_t codec;
#endif
    bool has_mic;          /* the radio has a local microphone route (false: test signal only) */
    void *ctx;
} m17l_atest_ops_t;

/* What the screens show: a consistent copy (m17l_atest_view) */
typedef struct {
    uint8_t state, err, action, source;
    uint8_t kind;                   /* the recording's mode (M17L_AT_KIND_*), M17L_AT_KIND_NONE without one */
    uint8_t play_kind;              /* what plays: 0 original, 1 3200, 2 1600 */
    uint8_t warn;                   /* M17L_ADIAG_W_* of the recording (0 at level 1) */
    bool saturated;                 /* the meter: a block peak reached -1 dBFS, or a sample was clipped */
    bool has_take, has_mic, skip_first, neutral_first;
    uint8_t level;                  /* M17L_ATEST_LEVEL */
    /* Meter (the last block, and since the meter started) */
    int16_t peak_db10, rms_db10, raw_peak_db10, hold_db10;
    uint32_t meter_samples, meter_clipped;
    /* Recording and playback */
    uint32_t rec_ms, cap_ms;        /* recorded so far; the most this mode allows in this pool */
    uint32_t play_ms, play_total_ms;
    uint32_t pool_bytes, pool_used;
    int16_t take_rms_db10, take_peak_db10, out_peak_db10;
    uint32_t take_clipped, out_clipped;
    /* Timing (audio task) and the stream */
    uint32_t codec_last_us, codec_max_us, codec_avg_us;
    uint32_t underruns, overruns, blocks;
    uint32_t cycles;                /* completed recording-and-playback cycles since boot */
} m17l_atest_view_t;

/* Read-only telemetry for the general diagnostics (Session 3): versioned, fixed layout, no audio. */
#define M17L_ATEST_TLM_VERSION 1u
typedef struct {
    uint8_t version;                /* M17L_ATEST_TLM_VERSION */
    uint8_t size;                   /* sizeof(m17l_atest_tlm_t): 64 on every target (checked) */
    uint8_t level;                  /* M17L_ATEST_LEVEL, 0 when the feature is off */
    uint8_t state;                  /* m17l_atest_state_t */
    uint8_t mode;                   /* the recording's mode, M17L_AT_KIND_*; 0xFF none */
    uint8_t play;                   /* 0 original, 1 3200, 2 1600 (the last playback) */
    uint8_t source;                 /* m17l_atest_source_t of the last action */
    uint8_t last_err;               /* the last m17l_atest_err_t other than NONE, since boot */
    uint32_t pool_bytes;            /* the recording pool's size */
    uint32_t pool_used;             /* bytes of it holding the current recording */
    uint32_t codec_last_us;         /* the last codec call (encode or decode of one 20 ms block), microseconds */
    uint32_t codec_max_us;          /* the longest since boot */
    uint32_t codec_avg_us;          /* running average (1/16 weight) */
    uint32_t saturated;             /* input samples at or above M17L_ATEST_CLIP, since boot */
    uint32_t out_clipped;           /* played samples at full scale, since boot */
    uint32_t underruns;             /* the stream's late blocks during tests, since boot */
    uint32_t overruns;              /* the stream's dropped blocks during tests, since boot */
    uint32_t blocks;                /* audio blocks handled, since boot */
    uint32_t sessions;              /* actions started, since boot */
    uint32_t cycles;                /* completed recording + playback cycles, since boot */
    uint32_t errors;                /* actions that ended in an error, since boot */
    uint16_t rec_ms, cap_ms;        /* the current recording, and its mode's capacity */
} m17l_atest_tlm_t;

typedef struct {
    const m17l_atest_ops_t *ops;
    uint8_t state, err, action, source;
    uint8_t a_kind, a_play, a_opt, play_kind;
    uint8_t last_err, stop_req, has_take, released;
    uint32_t t_acq;
    uint32_t seq;                   /* seqlock of the view (odd: the audio task is writing) */
    /* meter */
    uint16_t m_peak, m_hold;
    int16_t m_peak_db10, m_rms_db10, m_raw_db10, m_hold_db10;
    uint32_t m_blocks, m_clip;
    uint8_t m_sat, pad[3];
    /* test signal */
    uint32_t sig_pos;
    /* timing and counters */
    uint32_t c_last, c_max, c_avg16;
    uint32_t late0, drop0;
    uint32_t t_blocks, t_sat, t_oclip, t_under, t_over, t_sessions, t_errors;
#if M17L_ATEST_LEVEL >= 2
    m17l_adiag_t eng;
#endif
} m17l_atest_t;

/* Enter: the context must be zero-initialised once (static storage). ops must stay valid until m17l_atest_leave. */
int m17l_atest_enter(m17l_atest_t *t, const m17l_atest_ops_t *ops);
/* Leave: stops whatever runs, releases everything, wipes the pool. Always safe, in every state. */
void m17l_atest_leave(m17l_atest_t *t);

/* Actions (UI task, from a key press). 0, or a negative m17l_atest_err_t (nothing changed, or the state is ERROR). */
int m17l_atest_meter(m17l_atest_t *t, m17l_atest_source_t src);
int m17l_atest_record(m17l_atest_t *t, unsigned kind, m17l_atest_source_t src);
int m17l_atest_play(m17l_atest_t *t, unsigned opt);
/* Stop the running action: a recording is kept (processed), playback ends, the meter closes */
int m17l_atest_stop(m17l_atest_t *t);
/* Cancel: as stop, but a recording in progress is discarded; from ERROR back to IDLE or RECORDED */
void m17l_atest_cancel(m17l_atest_t *t);
/* Clear the recording (wipe the pool); only while nothing runs */
int m17l_atest_clear(m17l_atest_t *t);
/* Simulated shutdown / power-off: as leave, and the telemetry counters stay */
void m17l_atest_shutdown(m17l_atest_t *t);

/* UI task, each redraw or tick: timeouts, refusals, preemption and the end of STOPPING */
void m17l_atest_tick(m17l_atest_t *t);

/* Audio task: one 20 ms block. raw: the board's microphone samples (may be NULL), pcm: what the encoder would be
 * given (the integrator's high-pass and gain applied; may be NULL with the test signal). spk receives the block to
 * play. Returns true when the speaker should sound (PLAYING only). */
bool m17l_atest_block(m17l_atest_t *t, const int16_t *raw, const int16_t *pcm, int16_t spk[M17L_ATEST_BLOCK]);

void m17l_atest_view(const m17l_atest_t *t, m17l_atest_view_t *v);
void m17l_atest_telemetry(const m17l_atest_t *t, m17l_atest_tlm_t *out);
/* The telemetry as key/value text (keys "atest.*"), for an existing diagnostics view; never any audio */
void m17l_atest_kv(const m17l_atest_t *t, void (*kv)(void *ctx, const char *key, const char *value), void *ctx);

/* The recording length a mode allows in this build's pool, ms (0: not available) */
uint32_t m17l_atest_capacity_ms(unsigned kind);
const char *m17l_atest_state_name(unsigned state);
const char *m17l_atest_err_name(unsigned err);
/* Helpers exposed for the host tests */
int16_t m17l_atest_db10(uint32_t e);
void m17l_atest_signal(uint32_t pos, int16_t out[M17L_ATEST_BLOCK]);

#ifdef __cplusplus
}
#endif

#endif /* M17L_ATEST_LEVEL */
#endif /* M17L_ATEST_H */
