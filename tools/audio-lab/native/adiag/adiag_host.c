// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
//
// Phase 22B host shim: exposes the m17l_adiag candidate (built with M17L_AUDIO_DIAG=1) to the audio lab's Python
// simulator through ctypes. It plays the integrator's part on the host: the codec memory below stands in for the
// radio's static codec buffers, and the caller (Python) owns the pool, so "memory unavailable" and "codec memory
// unavailable" can be simulated. Host only; no file, device or network access.
#include "m17l_adiag.h"

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#define AH_API __declspec(dllexport)
#else
#define AH_API __attribute__((visibility("default")))
#endif

// The radio shares one union between the two encoders (radio_m17_static_codec_t); the host does the same so the
// diagnostic is exercised with aliased encoder memory, as it would be on the radio.
typedef struct {
    c2fx_scratch_t scratch;
    union { c2fx_enc_t e32; c2x1600_enc_t e16; } enc;
    union { c2fx_dec_t d32; c2x1600_dec_t d16; } dec;
} ah_codec_mem_t;

typedef struct {
    m17l_adiag_t diag;
    ah_codec_mem_t mem;
} ah_t;

AH_API int ah_abi_version(void) { return 3; }   // 3: Phase 22C (PCM16 kind, play options)
AH_API int ah_status_bytes(void) { return (int)sizeof(m17l_adiag_status_t); }
AH_API int ah_ctx_bytes(void) { return (int)sizeof(m17l_adiag_t); }
AH_API int ah_codec_bytes(void) { return (int)sizeof(ah_codec_mem_t); }

AH_API ah_t *ah_new(void) { return (ah_t *)calloc(1, sizeof(ah_t)); }
AH_API void ah_free(ah_t *h)
{
    if (h) {
        m17l_adiag_exit(&h->diag);
        free(h);
    }
}

// codec_ok == 0 simulates "codec memory not available" (the voice path holds it)
AH_API int ah_init(ah_t *h, uint8_t *pool, uint32_t pool_len, int codec_ok)
{
    m17l_adiag_codec_t c;
    memset(&c, 0, sizeof c);
    if (codec_ok) {
        c.enc3200 = &h->mem.enc.e32;
        c.enc1600 = &h->mem.enc.e16;
        c.dec3200 = &h->mem.dec.d32;
        c.dec1600 = &h->mem.dec.d16;
        c.scratch = &h->mem.scratch;
    }
    return m17l_adiag_init(&h->diag, pool, pool_len, &c);
}

AH_API void ah_exit(ah_t *h) { m17l_adiag_exit(&h->diag); }
AH_API uint32_t ah_capacity_ms(uint32_t pool_len, int kind) { return m17l_adiag_capacity_ms(pool_len, (m17l_adiag_kind_t)kind); }
AH_API int ah_monitor_start(ah_t *h) { return m17l_adiag_monitor_start(&h->diag); }
AH_API int ah_record_start(ah_t *h, uint32_t max_ms, int kind) { return m17l_adiag_record_start(&h->diag, max_ms, (m17l_adiag_kind_t)kind); }
AH_API int ah_mic_block(ah_t *h, const int16_t *raw, const int16_t *pcm) { return m17l_adiag_mic_block(&h->diag, raw, pcm); }
AH_API int ah_record_stop(ah_t *h) { return m17l_adiag_record_stop(&h->diag); }
AH_API int ah_process_step(ah_t *h) { return m17l_adiag_process_step(&h->diag); }
AH_API int ah_play_start(ah_t *h, int what) { return m17l_adiag_play_start(&h->diag, (m17l_adiag_play_t)what); }
AH_API int ah_play_start_opt(ah_t *h, int what, unsigned flags) { return m17l_adiag_play_start_opt(&h->diag, (m17l_adiag_play_t)what, flags); }
AH_API int ah_play_block(ah_t *h, int16_t *out) { return m17l_adiag_play_block(&h->diag, out); }
AH_API void ah_cancel(ah_t *h) { m17l_adiag_cancel(&h->diag); }
AH_API void ah_status(const ah_t *h, m17l_adiag_status_t *st) { m17l_adiag_status(&h->diag, st); }
AH_API uint8_t ah_alaw_enc(int16_t x) { return m17l_adiag_alaw_enc(x); }
AH_API int16_t ah_alaw_dec(uint8_t a) { return m17l_adiag_alaw_dec(a); }
AH_API int16_t ah_db10(uint32_t e) { return m17l_adiag_db10(e); }
