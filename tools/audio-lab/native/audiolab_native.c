// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
//
// Phase 22A audio lab: a small C ABI over the codecs the radio runs, for the offline lab (Python ctypes).
//   impl 0  "fx"   c2fx 1.0.0 (3200) and the c2x1600 prototype (1600): the fixed-point code the firmware compiles
//   impl 1  "ref"  the reference Codec 2 at the repository's pinned commit (only when built with AL_WITH_REF)
// Host only. Built locally from sources fetched by research/codec2/fetch.sh; never committed, never distributed.
// No file, device or network access: memory in, memory out.
#include "c2fx.h"
#include "c2x1600.h"
#ifdef AL_WITH_REF
#include <codec2/codec2.h>
#endif

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#define AL_API __declspec(dllexport)
#else
#define AL_API __attribute__((visibility("default")))
#endif

typedef struct al_codec {
    int impl, mode, spf;
    c2fx_scratch_t scratch;
    union {
        struct { c2fx_enc_t e; c2fx_dec_t d; } fx32;
        struct { c2x1600_enc_t e; c2x1600_dec_t d; } fx16;
    } u;
#ifdef AL_WITH_REF
    struct CODEC2 *ref;
#endif
} al_codec;

AL_API int al_abi_version(void) { return 1; }
AL_API const char *al_fx_version(void) { return c2fx_version(); }
AL_API int al_has_ref(void)
{
#ifdef AL_WITH_REF
    return 1;
#else
    return 0;
#endif
}

static void al_init_state(al_codec *c)
{
    if (c->impl == 0 && c->mode == 3200) {
        c2fx_enc_init(&c->u.fx32.e);
        c2fx_dec_init(&c->u.fx32.d);
    } else if (c->impl == 0) {
        c2x1600_enc_init(&c->u.fx16.e);
        c2x1600_dec_init(&c->u.fx16.d);
    }
}

AL_API al_codec *al_open(int impl, int mode)
{
    if (mode != 3200 && mode != 1600) return NULL;
    if (impl != 0 && !(impl == 1 && al_has_ref())) return NULL;
    al_codec *c = (al_codec *)calloc(1, sizeof(*c));
    if (!c) return NULL;
    c->impl = impl;
    c->mode = mode;
    c->spf = mode == 3200 ? C2FX_FRAME_LEN : C2X1600_FRAME_LEN;
#ifdef AL_WITH_REF
    if (impl == 1) {
        c->ref = codec2_create(mode == 3200 ? CODEC2_MODE_3200 : CODEC2_MODE_1600);
        if (!c->ref || codec2_samples_per_frame(c->ref) != c->spf || codec2_bytes_per_frame(c->ref) != 8) {
            if (c->ref) codec2_destroy(c->ref);
            free(c);
            return NULL;
        }
        return c;
    }
#endif
    al_init_state(c);
    return c;
}

AL_API int al_samples_per_frame(const al_codec *c) { return c ? c->spf : -1; }
AL_API int al_bytes_per_frame(const al_codec *c) { return c ? 8 : -1; }

/* Bytes of codec state the fixed-point implementation needs (encoder + decoder + scratch), as the firmware would
 * hold them statically. The reference allocates on the heap instead (see the bench's malloc counter). */
AL_API int al_state_bytes(int mode, int which)
{
    /* which: 0 encoder, 1 decoder, 2 scratch */
    if (mode == 3200) return which == 0 ? (int)sizeof(c2fx_enc_t) : which == 1 ? (int)sizeof(c2fx_dec_t) : (int)sizeof(c2fx_scratch_t);
    if (mode == 1600) return which == 0 ? (int)sizeof(c2x1600_enc_t) : which == 1 ? (int)sizeof(c2x1600_dec_t) : (int)sizeof(c2fx_scratch_t);
    return -1;
}

AL_API int al_encode(al_codec *c, const int16_t *pcm, uint8_t *bits)
{
    if (!c || !pcm || !bits) return -1;
#ifdef AL_WITH_REF
    if (c->impl == 1) {
        codec2_encode(c->ref, bits, (short *)pcm);
        return 0;
    }
#endif
    if (c->mode == 3200) c2fx_encode(&c->u.fx32.e, pcm, bits, &c->scratch);
    else c2x1600_encode(&c->u.fx16.e, pcm, bits, &c->scratch);
    return 0;
}

/* bits == NULL: a lost frame (concealment as the radio does it; the reference gets a silence frame instead) */
AL_API int al_decode(al_codec *c, const uint8_t *bits, int16_t *pcm)
{
    if (!c || !pcm) return -1;
#ifdef AL_WITH_REF
    if (c->impl == 1) {
        if (!bits) { memset(pcm, 0, (size_t)c->spf * sizeof(int16_t)); return 1; }
        codec2_decode(c->ref, (short *)pcm, bits);
        return 0;
    }
#endif
    if (c->mode == 3200) c2fx_decode(&c->u.fx32.d, bits, pcm, &c->scratch);
    else c2x1600_decode(&c->u.fx16.d, bits, pcm, &c->scratch);
    return bits ? 0 : 1;
}

/* End of a stream: the samples still inside the decoder. Returns how many were written (fx: 160, ref: 0). */
AL_API int al_flush(al_codec *c, int16_t *pcm)
{
    if (!c || !pcm) return -1;
    if (c->impl != 0) return 0;
    if (c->mode == 3200) { c2fx_dec_flush(&c->u.fx32.d, pcm); return C2FX_FRAME_LEN; }
    c2x1600_dec_flush(&c->u.fx16.d, pcm);
    return C2X1600_HALF_LEN;
}

AL_API void al_reset(al_codec *c)
{
    if (!c) return;
#ifdef AL_WITH_REF
    if (c->impl == 1) {
        codec2_destroy(c->ref);
        c->ref = codec2_create(c->mode == 3200 ? CODEC2_MODE_3200 : CODEC2_MODE_1600);
        return;
    }
#endif
    al_init_state(c);
}

AL_API void al_close(al_codec *c)
{
    if (!c) return;
#ifdef AL_WITH_REF
    if (c->ref) codec2_destroy(c->ref);
#endif
    free(c);
}
