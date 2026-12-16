/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/*
 * M17Link local audio diagnostics ("Audio Test"), Phase 22B/22C. Built by the host audio lab (tools/audio-lab/native)
 * and, since Phase 22C, linked into the firmware only when CONFIG_M17LINK_AUDIO_TEST is 2 or 3 (overlay 1300,
 * copied in by firmware/scripts/sync_tree.sh). No profile turns that switch on by default.
 *
 * Compile-time switch: M17L_AUDIO_DIAG. Without it (or with it 0) this file and m17l_adiag.c compile to nothing, so a
 * build that copies them in by accident gains no code and no RAM.
 *
 * What it does: record-then-play self-listening on one radio, with no radio transmission of any kind.
 *   Test microphone   levels of each 20 ms mic block (nothing stored, speaker silent)
 *   Record            into a pool the integrator owns, while the speaker is silent (no acoustic feedback path). What
 *                     is kept depends on the take's kind:
 *                       ORIGINAL  the mic PCM the encoder would see, as G.711 A-law (8,000 B/s)
 *                       C3200     Codec 2 3200 frames, encoded live block by block (c2fx: the TX encoder's
 *                                 workload; 400 B/s)
 *                       C1600     Codec 2 1600 frames, encoded live in halves (c2x1600; 200 B/s)
 *                       COMPARE   A-law, then both codecs encoded from it after the take (not real time), so all
 *                                 three playbacks are the SAME take (8,600 B/s: a large pool only)
 *   Play              original (A-law), Codec 2 3200 or Codec 2 1600, one 20 ms block per call; the mic is not read
 *
 * Isolation (by construction, checked by the host tests on the object file):
 *   - It references no radio, modem, PTT, transmitter, channel or network symbol: its only external symbols are the
 *     codec functions (c2fx_*, c2x1600_*) and memset.
 *   - It never reads a microphone or writes a speaker: the integrator hands it blocks and plays what it returns.
 *   - Mic blocks are refused unless it is recording or monitoring; output blocks are produced only while playing, and
 *     the two states are exclusive.
 *   - No heap. The pool and the codec memory are given by the integrator (typically: an evaluation build's static
 *     pool, and the voice path's static codec memory while the voice path is idle). m17l_adiag_exit() wipes the pool.
 *
 * Per-sample work avoids int64 and %, per RadioFoundry's fxp.h rules for C-SKY.
 */
#ifndef M17L_ADIAG_H
#define M17L_ADIAG_H

#include <stdint.h>

#ifndef M17L_AUDIO_DIAG
#define M17L_AUDIO_DIAG 0
#endif

#if M17L_AUDIO_DIAG

#include "c2fx.h"
#include "c2x1600.h"

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_ADIAG_BLOCK 160u            /* samples per call: 20 ms at 8 kHz, the audio task's block */
#define M17L_ADIAG_RATE 8000u
/* Kinds of take, and the pool bytes each keeps per 20 ms block (+ a fixed overhead: one look-ahead flush frame per
 * codec): COMPARE 160 + 8 + 4 (+16), ORIGINAL 160, C3200 8 (+8), C1600 4 (+8), PCM16 320 */
typedef enum {
    M17L_ADIAG_COMPARE = 0, M17L_ADIAG_ORIGINAL = 1, M17L_ADIAG_C3200 = 2, M17L_ADIAG_C1600 = 3,
    M17L_ADIAG_PCM16 = 4      /* Phase 22C: the uncoded original as 16-bit PCM, lossless (320 B a block, 16,000 B/s) */
} m17l_adiag_kind_t;
#define M17L_ADIAG_KIND_LAST M17L_ADIAG_PCM16
#define M17L_ADIAG_BYTES_PER_BLOCK 172u  /* COMPARE */
#define M17L_ADIAG_POOL_OVERHEAD 16u     /* COMPARE */
/* Pool bytes for a COMPARE take of ms milliseconds (rounded up to whole 1600 frames) */
#define M17L_ADIAG_POOL_FOR_MS(ms) ((((uint32_t)(ms) + 39u) / 40u) * 2u * M17L_ADIAG_BYTES_PER_BLOCK + M17L_ADIAG_POOL_OVERHEAD)
#ifndef M17L_ADIAG_MAX_MS
#define M17L_ADIAG_MAX_MS 10000u         /* the longest recording offered, whatever the pool */
#endif
#define M17L_ADIAG_MIN_MS 1000u          /* a pool that cannot hold 1 s is "memory unavailable" */
#define M17L_ADIAG_MIN_REC_MS 300u       /* shorter recordings are "empty" */
#define M17L_ADIAG_CLIP 32000            /* |sample| at or above this counts as clipped (-0.21 dBFS) */
#define M17L_ADIAG_SILENT_DB10 (-500)    /* recording RMS under -50.0 dBFS: silence warning */
#define M17L_ADIAG_DB10_NONE (-999)      /* level of digital silence (no energy) */

typedef enum {
    M17L_ADIAG_OFF = 0,     /* not entered (or exited): pool and codec memory not held */
    M17L_ADIAG_IDLE,        /* entered, nothing recorded */
    M17L_ADIAG_MONITOR,     /* Test microphone: levels only */
    M17L_ADIAG_RECORDING,
    M17L_ADIAG_PROCESSING,  /* encoding the take, not real time */
    M17L_ADIAG_READY,       /* a processed take can be played */
    M17L_ADIAG_PLAYING,
    M17L_ADIAG_ERROR        /* see err; m17l_adiag_cancel() returns to IDLE (or OFF if nothing is held) */
} m17l_adiag_state_t;

typedef enum {
    M17L_ADIAG_E_NONE = 0,
    M17L_ADIAG_E_NO_MEMORY,   /* no pool, or a pool under 1 s */
    M17L_ADIAG_E_CODEC,       /* codec memory not available (voice path busy) */
    M17L_ADIAG_E_EMPTY,       /* the recording was shorter than M17L_ADIAG_MIN_REC_MS */
    M17L_ADIAG_E_STATE,       /* the call is not allowed in this state (nothing changed) */
    M17L_ADIAG_E_ARG
} m17l_adiag_err_t;

/* PLAY_ORIGINAL plays the take's uncoded copy: A-law for COMPARE and ORIGINAL, 16-bit PCM for PCM16 */
typedef enum { M17L_ADIAG_PLAY_ORIGINAL = 0, M17L_ADIAG_PLAY_3200 = 1, M17L_ADIAG_PLAY_1600 = 2 } m17l_adiag_play_t;
/* Phase 22C play options (m17l_adiag_play_start_opt). Diagnostic playback only: no codec, frame or golden vector
 * changes. SKIP_FIRST (1600): frame 0 is the encoder's all-zero start-up placeholder (c2x1600_encode_half's first
 * output), which decodes as a click of about 40 ms (docs/phase22c/STARTUP_CLICK.md); it is played as 40 ms of
 * silence and the decoder starts at frame 1. No effect on the other playbacks. */
#define M17L_ADIAG_PF_SKIP_FIRST 0x01u
/* NEUTRAL_FIRST (1600): frame 0 is decoded as the encoder's own silence frame after warm-up (00 00 00 00 25 75 dd f2:
 * the same zero voicing, pitch and energy, LSPs spread evenly instead of all-zero indices). Removes the click on every
 * synthetic input of the Phase 22C study, where SKIP_FIRST leaves one (research/audio-lab/phase22c/CLICK_RESULTS.md).
 * The stored frame is not changed. At most one of the two options. */
#define M17L_ADIAG_PF_NEUTRAL_FIRST 0x02u

#define M17L_ADIAG_W_CLIP 0x01u     /* input reached M17L_ADIAG_CLIP */
#define M17L_ADIAG_W_SILENCE 0x02u  /* the take's RMS is under M17L_ADIAG_SILENT_DB10 */
#define M17L_ADIAG_W_FULL 0x04u     /* recording stopped because the pool or the time limit was reached */
#define M17L_ADIAG_W_OUT_CLIP 0x08u /* a decoded block reached full scale (+/-32767) */

/* Codec memory lent by the integrator for as long as the mode is entered (the radio: its static codec buffers while
 * no call is active). The 3200 and 1600 encoders may share memory (a union), and so may the decoders: only one runs at
 * a time. NULL members: codec unavailable. */
typedef struct {
    c2fx_enc_t *enc3200;
    c2fx_dec_t *dec3200;
    c2x1600_enc_t *enc1600;
    c2x1600_dec_t *dec1600;
    c2fx_scratch_t *scratch;
} m17l_adiag_codec_t;

/* Level figures, in tenths of dBFS (M17L_ADIAG_DB10_NONE for none). dBFS: 0 = a full-scale square wave's RMS / peak */
typedef struct {
    int16_t peak_db10;      /* last block: peak */
    int16_t rms_db10;       /* last block: RMS */
    int16_t raw_peak_db10;  /* last block: peak of the raw mic before the integrator's filter and limiter */
    int16_t hold_db10;      /* the highest block peak since recording/monitoring started */
} m17l_adiag_levels_t;

typedef struct {
    uint8_t state, err, play, warn;
    uint8_t kind, pad8[3];
    uint32_t rec_samples;      /* recorded so far */
    uint32_t cap_samples;      /* the most this take can hold (pool and time limit) */
    uint32_t pos;              /* processing: blocks done; playing: samples played */
    uint32_t total;            /* processing: blocks to do; playing: samples to play */
    uint32_t clip_samples;     /* recorded samples at or above M17L_ADIAG_CLIP (after processing by the integrator) */
    uint32_t raw_clip_samples; /* raw mic samples at or above M17L_ADIAG_CLIP */
    uint32_t out_clip_samples; /* played samples at +/-32767 */
    int16_t take_rms_db10;     /* RMS of the whole take */
    int16_t take_peak_db10;
    int16_t out_peak_db10;     /* playback: highest block peak so far */
    int16_t pad;
    m17l_adiag_levels_t lv;
    uint32_t cycles;           /* completed record-process-play cycles since init (diagnostics) */
} m17l_adiag_status_t;

typedef struct {
    uint8_t state, err, play, warn;
    uint8_t kind, pflags, pad8[2];   /* pflags: the playback's M17L_ADIAG_PF_* (Phase 22C; was padding) */
    uint8_t *pool;
    uint32_t pool_len;
    m17l_adiag_codec_t codec;
    uint32_t cap_blocks, rec_blocks;
    uint32_t pos, total;
    uint32_t clip, raw_clip, out_clip;
    uint32_t e_sum;            /* take energy: sum of block mean (|x| >> 4)^2, at most 1,000 x 2^22 (no int64) */
    uint16_t peak, hold, out_peak;
    m17l_adiag_levels_t lv;
    uint32_t cycles;
    int16_t work[M17L_ADIAG_BLOCK];   /* processing's PCM block: here, not on the caller's stack (C-SKY task margins) */
} m17l_adiag_t;

/* Phase 25.1 (PR #12 review): the documented sizes on a 32-bit target (C-SKY), checked where they apply */
#if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201112L && defined(UINTPTR_MAX) && UINTPTR_MAX == 0xFFFFFFFFu
_Static_assert(sizeof(m17l_adiag_status_t) == 56, "m17l_adiag_status_t is 56 B on 32-bit targets (adiag.py checks it)");
_Static_assert(sizeof(m17l_adiag_t) == 408, "m17l_adiag_t is 408 B on 32-bit targets (docs/phase22b)");
#endif

/* The context must be zero-initialised before its FIRST m17l_adiag_init (static storage, or memset): init reads
 * a->state to decide whether to leave an earlier session, and a stale non-OFF state with a stale pool would make it
 * wipe memory it does not own (PR #12 review, research/audio-lab/phase25-1/uninit_ctx.c).
 * m17l_adiag_exit does not re-initialise the borrowed codec memory: the voice path must initialise its encoder and
 * decoder before their next use (IR-22B-1(d)).
 * Enter the mode. pool may be NULL (then every recording fails with E_NO_MEMORY, monitoring still works). Returns 0 or
 * a negative m17l_adiag_err_t. Calling it again while entered re-enters cleanly (the old take is wiped). */
int m17l_adiag_init(m17l_adiag_t *a, uint8_t *pool, uint32_t pool_len, const m17l_adiag_codec_t *codec);
/* Leave the mode: stops whatever runs, wipes the pool, forgets the pool and the codec memory. Always safe. */
void m17l_adiag_exit(m17l_adiag_t *a);

/* The recording length this pool allows for a kind of take, ms (0: under 1 s, memory unavailable) */
uint32_t m17l_adiag_capacity_ms(uint32_t pool_len, m17l_adiag_kind_t kind);

int m17l_adiag_monitor_start(m17l_adiag_t *a);
/* Start a take of a kind, at most max_ms long (0: as long as allowed). The previous take is discarded. */
int m17l_adiag_record_start(m17l_adiag_t *a, uint32_t max_ms, m17l_adiag_kind_t kind);
/* One 20 ms mic block. raw: the board's samples (levels only; may be NULL), pcm: what the encoder would be given
 * (the integrator's high-pass and limiter applied). Monitoring: levels only. Recording: stored; returns 1 while
 * recording continues, 0 when the take is full (then it is PROCESSING or READY). Negative: an error (nothing
 * stored). C3200/C1600 takes encode here: call it where the encoder would run (the audio task). */
int m17l_adiag_mic_block(m17l_adiag_t *a, const int16_t *raw, const int16_t pcm[M17L_ADIAG_BLOCK]);
/* End the take: PROCESSING (codec takes: flush or encode), READY (ORIGINAL) or ERROR/E_EMPTY when it is too
 * short. From MONITOR: back to IDLE. */
int m17l_adiag_record_stop(m17l_adiag_t *a);
/* One block of encoding. Returns 1 while more remain, 0 when the take is READY. E_ARG from play_start: that
 * playback is not part of this kind of take. */
int m17l_adiag_process_step(m17l_adiag_t *a);
int m17l_adiag_play_start(m17l_adiag_t *a, m17l_adiag_play_t what);
/* The same with M17L_ADIAG_PF_* options (unknown bits: E_ARG). play_start(a, w) == play_start_opt(a, w, 0) */
int m17l_adiag_play_start_opt(m17l_adiag_t *a, m17l_adiag_play_t what, unsigned flags);
/* One 20 ms output block. Returns 1 with a block in out, 0 at the end (out is silence; the state is READY again). */
int m17l_adiag_play_block(m17l_adiag_t *a, int16_t out[M17L_ADIAG_BLOCK]);
/* Cancel: RECORDING/PROCESSING/MONITOR/ERROR -> IDLE (the take is wiped); PLAYING -> READY (the take is kept). */
void m17l_adiag_cancel(m17l_adiag_t *a);
void m17l_adiag_status(const m17l_adiag_t *a, m17l_adiag_status_t *st);

/* Helpers, exposed for the host tests */
uint8_t m17l_adiag_alaw_enc(int16_t x);
int16_t m17l_adiag_alaw_dec(uint8_t a);
/* 10 x 10 log10(e / 2^22) rounded, e = (x / 16)^2 scale (2^22 = full scale); M17L_ADIAG_DB10_NONE for e == 0 */
int16_t m17l_adiag_db10(uint32_t e);

#ifdef __cplusplus
}
#endif

#endif /* M17L_AUDIO_DIAG */
#endif /* M17L_ADIAG_H */
