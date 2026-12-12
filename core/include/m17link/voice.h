/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 * Codec 2 voice for M17 stream payloads. Codec 2 (LGPL-2.1) is loaded at run
 * time from a shared library; nothing of it is compiled into M17Link Core.
 * 3200 bit/s: two 8-byte Codec 2 frames per 16-byte payload (voice only).
 * 1600 bit/s: one 8-byte frame (payload bytes 0-7) + 8 data bytes (8-15). */
#ifndef M17LINK_VOICE_H
#define M17LINK_VOICE_H
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
#ifdef __cplusplus
extern "C" {
#endif

#define M17_VOICE_SAMPLES 320   /* 40 ms at 8 kHz per stream frame */

/* Load libcodec2 (path, or NULL to try M17LINK_CODEC2 and default names).
 * Returns 0 on success. Safe to call more than once. */
int  m17_voice_load(const char *path);
bool m17_voice_available(void);
const char *m17_voice_error(void);

typedef struct m17_voice m17_voice_t;
m17_voice_t *m17_voice_new(int bitrate /* 3200 or 1600 */);
void m17_voice_free(m17_voice_t *v);
/* payload (16 bytes) -> 320 PCM samples. Returns 320 or -1. */
int m17_voice_decode(m17_voice_t *v, const uint8_t payload[16], int16_t pcm[M17_VOICE_SAMPLES]);
/* A frame that was lost or not trusted -> 320 samples, as the radio conceals it (c2fx's rule): the last good frame
 * again, 3.125 dB quieter each 20 ms, for up to 80 ms, then silence. Keeps the audio's timing. Returns 320 or -1. */
int m17_voice_conceal(m17_voice_t *v, int16_t pcm[M17_VOICE_SAMPLES]);
/* A new call: forget the last frame (no concealment across calls). */
void m17_voice_reset(m17_voice_t *v);
/* 320 PCM samples -> payload. For 1600, data8 (may be NULL = zeros) fills bytes 8-15. */
int m17_voice_encode(m17_voice_t *v, const int16_t pcm[M17_VOICE_SAMPLES], const uint8_t *data8,
                     uint8_t payload[16]);
#ifdef __cplusplus
}
#endif
#endif
