/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/* M17Link local audio diagnostics (Phase 22B candidate): see m17l_adiag.h. Builds empty without M17L_AUDIO_DIAG. */
#include "m17l_adiag.h"

#if M17L_AUDIO_DIAG

#include <string.h>

#if M17L_ADIAG_MAX_MS > 20000u
#error "M17L_ADIAG_MAX_MS: the take energy is summed in 32 bits (at most 1,000 blocks)"
#endif

/* round(log2(1 + i / 256) * 256): the fraction of a base-2 logarithm in Q8 */
static const uint8_t log2_frac[256] = {
    0,   1,   3,   4,   6,   7,   9,   10,  11,  13,  14,  16,  17,  18,  20,  21,
    22,  24,  25,  26,  28,  29,  30,  32,  33,  34,  36,  37,  38,  40,  41,  42,
    44,  45,  46,  47,  49,  50,  51,  52,  54,  55,  56,  57,  59,  60,  61,  62,
    63,  65,  66,  67,  68,  69,  71,  72,  73,  74,  75,  77,  78,  79,  80,  81,
    82,  84,  85,  86,  87,  88,  89,  90,  92,  93,  94,  95,  96,  97,  98,  99,
    100, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 116, 117,
    118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 130, 131, 132, 133,
    134, 135, 136, 137, 138, 139, 140, 141, 142, 143, 144, 145, 146, 147, 148, 149,
    150, 151, 152, 153, 154, 155, 155, 156, 157, 158, 159, 160, 161, 162, 163, 164,
    165, 166, 167, 168, 169, 169, 170, 171, 172, 173, 174, 175, 176, 177, 178, 178,
    179, 180, 181, 182, 183, 184, 185, 185, 186, 187, 188, 189, 190, 191, 192, 192,
    193, 194, 195, 196, 197, 198, 198, 199, 200, 201, 202, 203, 203, 204, 205, 206,
    207, 208, 208, 209, 210, 211, 212, 212, 213, 214, 215, 216, 216, 217, 218, 219,
    220, 220, 221, 222, 223, 224, 224, 225, 226, 227, 228, 228, 229, 230, 231, 231,
    232, 233, 234, 234, 235, 236, 237, 238, 238, 239, 240, 241, 241, 242, 243, 244,
    244, 245, 246, 247, 247, 248, 249, 249, 250, 251, 252, 252, 253, 254, 255, 255,
};

#define FULL_E (1u << 22)

int16_t m17l_adiag_db10(uint32_t e)
{
    if (e == 0)
        return M17L_ADIAG_DB10_NONE;
    if (e > FULL_E)
        e = FULL_E;
    int n = 0;
    while ((e >> n) > 1u)
        n++;
    uint32_t f = n >= 8 ? (e >> (n - 8)) & 255u : (e << (8 - n)) & 255u;
    int32_t rel = (int32_t)(22 * 256) - (n * 256 + (int32_t)log2_frac[f]);   /* >= 0 */
    int32_t d = (rel * 30103 + 128000) / 256000;                               /* 10 x dB below full scale */
    return (int16_t)(d > 998 ? -998 : -d);
}

/* G.711 A-law, 16-bit linear in and out (the 13-bit law on the top 13 bits) */
uint8_t m17l_adiag_alaw_enc(int16_t x)
{
    static const int16_t seg_end[8] = {0x1F, 0x3F, 0x7F, 0xFF, 0x1FF, 0x3FF, 0x7FF, 0xFFF};
    int v = x >> 3;
    uint8_t mask;
    if (v >= 0) {
        mask = 0xD5;
    } else {
        mask = 0x55;
        v = -v - 1;
    }
    int seg = 0;
    while (seg < 8 && v > seg_end[seg])
        seg++;
    if (seg >= 8)
        return (uint8_t)(0x7F ^ mask);
    int a = seg << 4;
    a |= seg < 2 ? (v >> 1) & 0x0F : (v >> seg) & 0x0F;
    return (uint8_t)(a ^ mask);
}

int16_t m17l_adiag_alaw_dec(uint8_t a)
{
    a ^= 0x55;
    int t = (a & 0x0F) << 4;
    int seg = (a & 0x70) >> 4;
    if (seg == 0)
        t += 8;
    else if (seg == 1)
        t += 0x108;
    else
        t = (t + 0x108) << (seg - 1);
    return (int16_t)((a & 0x80) ? t : -t);
}

/* Pool layout of a take of cap_blocks blocks (even for COMPARE and C1600), each region present only in its kinds:
 *   A-law      cap x 160 B                (COMPARE, ORIGINAL)
 *   3200       (cap + 1) x 8 B            (COMPARE, C3200): a frame a block, plus the look-ahead flush frame
 *   1600       (cap / 2 + 1) x 8 B        (COMPARE, C1600): a frame per two blocks, plus the flush frame */
static int has_alaw(unsigned k) { return k == M17L_ADIAG_COMPARE || k == M17L_ADIAG_ORIGINAL; }
static int has_pcm(unsigned k) { return k == M17L_ADIAG_PCM16; }
/* bytes of the uncoded copy a block: A-law 160, PCM16 320, none 0 */
static uint32_t orig_bytes(unsigned k) { return has_alaw(k) ? M17L_ADIAG_BLOCK : has_pcm(k) ? 2u * M17L_ADIAG_BLOCK : 0u; }
static int has3200(unsigned k) { return k == M17L_ADIAG_COMPARE || k == M17L_ADIAG_C3200; }
static int has1600(unsigned k) { return k == M17L_ADIAG_COMPARE || k == M17L_ADIAG_C1600; }
static uint32_t off3200(const m17l_adiag_t *a) { return a->cap_blocks * orig_bytes(a->kind); }
static uint32_t off1600(const m17l_adiag_t *a) { return off3200(a) + (has3200(a->kind) ? (a->cap_blocks + 1u) * 8u : 0u); }
static uint32_t used_bytes(const m17l_adiag_t *a)
{
    return off1600(a) + (has1600(a->kind) ? (a->cap_blocks / 2u + 1u) * 8u : 0u);
}

static uint32_t cap_blocks_for(uint32_t pool_len, unsigned kind)
{
    /* per block in eighths of a byte (a 1600 frame is 4 B a block), and the fixed flush frames */
    uint32_t per8 = orig_bytes(kind) * 8u + (has3200(kind) ? 64u : 0u) + (has1600(kind) ? 32u : 0u);
    uint32_t over = (has3200(kind) ? 8u : 0u) + (has1600(kind) ? 8u : 0u);
    if (kind > (unsigned)M17L_ADIAG_KIND_LAST || pool_len < over)
        return 0;
    uint32_t b = ((pool_len - over) / per8) * 8u + (((pool_len - over) % per8) * 8u) / per8;
    b &= ~1u;                                    /* whole 40 ms */
    if (b > M17L_ADIAG_MAX_MS / 20u)
        b = (M17L_ADIAG_MAX_MS / 20u) & ~1u;
    return b;
}

uint32_t m17l_adiag_capacity_ms(uint32_t pool_len, m17l_adiag_kind_t kind)
{
    uint32_t ms = cap_blocks_for(pool_len, (unsigned)kind) * 20u;
    return ms < M17L_ADIAG_MIN_MS ? 0 : ms;
}

static int fail(m17l_adiag_t *a, m17l_adiag_err_t e)
{
    a->state = M17L_ADIAG_ERROR;
    a->err = (uint8_t)e;
    return -(int)e;
}

static void clear_levels(m17l_adiag_t *a)
{
    a->lv.peak_db10 = a->lv.rms_db10 = a->lv.raw_peak_db10 = a->lv.hold_db10 = M17L_ADIAG_DB10_NONE;
    a->hold = 0;
}

static void clear_take(m17l_adiag_t *a)
{
    if (a->pool != NULL && a->cap_blocks != 0)
        memset(a->pool, 0, used_bytes(a));
    a->cap_blocks = a->rec_blocks = 0;
    a->pos = a->total = 0;
    a->clip = a->raw_clip = a->out_clip = 0;
    a->e_sum = 0;
    a->peak = a->out_peak = 0;
    a->warn = 0;
    clear_levels(a);
}

int m17l_adiag_init(m17l_adiag_t *a, uint8_t *pool, uint32_t pool_len, const m17l_adiag_codec_t *codec)
{
    if (a == NULL)
        return -(int)M17L_ADIAG_E_ARG;
    uint32_t cycles = a->state != M17L_ADIAG_OFF ? a->cycles : 0;
    if (a->state != M17L_ADIAG_OFF)
        m17l_adiag_exit(a);
    memset(a, 0, sizeof *a);
    a->cycles = cycles;
    a->pool = pool;
    a->pool_len = pool != NULL ? pool_len : 0;
    if (codec != NULL)
        a->codec = *codec;
    if (a->pool != NULL)
        memset(a->pool, 0, a->pool_len);
    a->state = M17L_ADIAG_IDLE;
    clear_levels(a);
    return 0;
}

void m17l_adiag_exit(m17l_adiag_t *a)
{
    if (a == NULL)
        return;
    if (a->pool != NULL)
        memset(a->pool, 0, a->pool_len);
    uint32_t cycles = a->cycles;
    memset(a, 0, sizeof *a);
    a->cycles = cycles;
    a->state = M17L_ADIAG_OFF;
}

static int codec_ok(const m17l_adiag_t *a, unsigned kind)
{
    const m17l_adiag_codec_t *c = &a->codec;
    if (has3200(kind) && !(c->enc3200 && c->dec3200 && c->scratch))
        return 0;
    if (has1600(kind) && !(c->enc1600 && c->dec1600 && c->scratch))
        return 0;
    return 1;
}

int m17l_adiag_monitor_start(m17l_adiag_t *a)
{
    if (a == NULL)
        return -(int)M17L_ADIAG_E_ARG;
    if (a->state != M17L_ADIAG_IDLE && a->state != M17L_ADIAG_READY && a->state != M17L_ADIAG_ERROR)
        return -(int)M17L_ADIAG_E_STATE;
    clear_take(a);
    a->err = M17L_ADIAG_E_NONE;
    a->state = M17L_ADIAG_MONITOR;
    return 0;
}

int m17l_adiag_record_start(m17l_adiag_t *a, uint32_t max_ms, m17l_adiag_kind_t kind)
{
    if (a == NULL || (unsigned)kind > (unsigned)M17L_ADIAG_KIND_LAST)
        return -(int)M17L_ADIAG_E_ARG;
    if (a->state != M17L_ADIAG_IDLE && a->state != M17L_ADIAG_READY && a->state != M17L_ADIAG_ERROR)
        return -(int)M17L_ADIAG_E_STATE;
    clear_take(a);
    a->err = M17L_ADIAG_E_NONE;
    a->kind = (uint8_t)kind;
    uint32_t cap = cap_blocks_for(a->pool_len, (unsigned)kind);
    if (a->pool == NULL || cap * 20u < M17L_ADIAG_MIN_MS)
        return fail(a, M17L_ADIAG_E_NO_MEMORY);
    if (!codec_ok(a, (unsigned)kind))
        return fail(a, M17L_ADIAG_E_CODEC);
    if (max_ms != 0) {
        uint32_t want = ((max_ms + 39u) / 40u) * 2u;
        if (want < cap)
            cap = want;
    }
    a->cap_blocks = cap;
    if (kind == M17L_ADIAG_C3200)
        c2fx_enc_init(a->codec.enc3200);
    else if (kind == M17L_ADIAG_C1600)
        c2x1600_enc_init(a->codec.enc1600);
    a->state = M17L_ADIAG_RECORDING;
    return 0;
}

static uint16_t block_peak(const int16_t *x, uint32_t *clipped)
{
    uint32_t p = 0;
    for (unsigned i = 0; i < M17L_ADIAG_BLOCK; i++) {
        int v = x[i];
        uint32_t m = (uint32_t)(v < 0 ? -v : v);
        if (m > p)
            p = m;
        if (m >= (uint32_t)M17L_ADIAG_CLIP)
            (*clipped)++;
    }
    return (uint16_t)(p > 32767u ? 32767u : p);
}

static int16_t peak_db10(uint32_t p) { return m17l_adiag_db10((p * p) >> 8); }

int m17l_adiag_mic_block(m17l_adiag_t *a, const int16_t *raw, const int16_t pcm[M17L_ADIAG_BLOCK])
{
    if (a == NULL || pcm == NULL)
        return -(int)M17L_ADIAG_E_ARG;
    if (a->state != M17L_ADIAG_RECORDING && a->state != M17L_ADIAG_MONITOR)
        return -(int)M17L_ADIAG_E_STATE;
    uint32_t clipped = 0, raw_clipped = 0, e = 0;
    uint16_t p = block_peak(pcm, &clipped);
    for (unsigned i = 0; i < M17L_ADIAG_BLOCK; i++) {
        int v = pcm[i];
        uint32_t m = (uint32_t)(v < 0 ? -v : v) >> 4;
        e += m * m;                    /* <= 160 x 2^22: fits */
    }
    e /= M17L_ADIAG_BLOCK;
    a->lv.peak_db10 = peak_db10(p);
    a->lv.rms_db10 = m17l_adiag_db10(e);
    if (raw != NULL)
        a->lv.raw_peak_db10 = peak_db10(block_peak(raw, &raw_clipped));
    if (p > a->hold) {
        a->hold = p;
        a->lv.hold_db10 = a->lv.peak_db10;
    }
    a->clip += clipped;
    a->raw_clip += raw_clipped;
    if (clipped || raw_clipped)
        a->warn |= M17L_ADIAG_W_CLIP;
    if (a->state == M17L_ADIAG_MONITOR)
        return 1;

    uint32_t k = a->rec_blocks;
    if (has_alaw(a->kind)) {
        uint8_t *dst = a->pool + k * M17L_ADIAG_BLOCK;
        for (unsigned i = 0; i < M17L_ADIAG_BLOCK; i++)
            dst[i] = m17l_adiag_alaw_enc(pcm[i]);
    } else if (has_pcm(a->kind)) {
        uint8_t *dst = a->pool + k * 2u * M17L_ADIAG_BLOCK;     /* little-endian, whatever the CPU */
        for (unsigned i = 0; i < M17L_ADIAG_BLOCK; i++) {
            uint16_t v = (uint16_t)pcm[i];
            dst[2u * i] = (uint8_t)v;
            dst[2u * i + 1u] = (uint8_t)(v >> 8);
        }
    } else if (a->kind == M17L_ADIAG_C3200) {
        c2fx_encode(a->codec.enc3200, pcm, a->pool + off3200(a) + k * 8u, a->codec.scratch);
    } else {
        uint8_t bits[8];
        c2x1600_encode_half(a->codec.enc1600, pcm, bits, a->codec.scratch);
        if ((k & 1u) == 0)
            memcpy(a->pool + off1600(a) + (k / 2u) * 8u, bits, 8);
    }
    a->e_sum += e;                      /* <= 1,000 blocks x 2^22: fits */
    if (p > a->peak)
        a->peak = p;
    a->rec_blocks++;
    if (a->rec_blocks >= a->cap_blocks) {
        a->warn |= M17L_ADIAG_W_FULL;
        (void)m17l_adiag_record_stop(a);
        return 0;
    }
    return 1;
}

int m17l_adiag_record_stop(m17l_adiag_t *a)
{
    if (a == NULL)
        return -(int)M17L_ADIAG_E_ARG;
    if (a->state == M17L_ADIAG_MONITOR) {
        a->state = M17L_ADIAG_IDLE;
        return 0;
    }
    if (a->state != M17L_ADIAG_RECORDING)
        return -(int)M17L_ADIAG_E_STATE;
    if (a->rec_blocks * 20u < M17L_ADIAG_MIN_REC_MS) {
        clear_take(a);
        return fail(a, M17L_ADIAG_E_EMPTY);
    }
    uint32_t e = a->e_sum / (a->rec_blocks ? a->rec_blocks : 1u);
    if (m17l_adiag_db10(e) < M17L_ADIAG_SILENT_DB10)
        a->warn |= M17L_ADIAG_W_SILENCE;
    a->pos = 0;
    if (a->kind == M17L_ADIAG_C3200) {
        a->total = 1u;                           /* one zero block flushes the encoder's look-ahead */
    } else if (a->kind == M17L_ADIAG_C1600) {
        a->total = 2u + (a->rec_blocks & 1u);    /* complete the open frame with silence, then one flush frame */
    } else {
        if (a->rec_blocks & 1u) {                /* whole 1600 frames: drop the odd last 20 ms (its A-law too) */
            a->rec_blocks--;
            memset(a->pool + a->rec_blocks * orig_bytes(a->kind), 0, orig_bytes(a->kind));
        }
        if (a->kind == M17L_ADIAG_ORIGINAL || a->kind == M17L_ADIAG_PCM16) {
            a->total = 0;
            a->state = M17L_ADIAG_READY;
            return 0;
        }
        a->total = 2u * (a->rec_blocks + 2u);    /* two passes of the take and two zero blocks each */
    }
    a->state = M17L_ADIAG_PROCESSING;
    return 0;
}

int m17l_adiag_process_step(m17l_adiag_t *a)
{
    if (a == NULL)
        return -(int)M17L_ADIAG_E_ARG;
    if (a->state != M17L_ADIAG_PROCESSING)
        return -(int)M17L_ADIAG_E_STATE;
    if (a->kind != M17L_ADIAG_COMPARE) {
        /* C3200 / C1600: flush the live encoder with zero blocks */
        int16_t *z = a->work;
        uint32_t k = a->rec_blocks + a->pos;
        memset(z, 0, M17L_ADIAG_BLOCK * sizeof z[0]);
        if (a->kind == M17L_ADIAG_C3200) {
            c2fx_encode(a->codec.enc3200, z, a->pool + off3200(a) + k * 8u, a->codec.scratch);
        } else {
            uint8_t bits[8];
            c2x1600_encode_half(a->codec.enc1600, z, bits, a->codec.scratch);
            if ((k & 1u) == 0)
                memcpy(a->pool + off1600(a) + (k / 2u) * 8u, bits, 8);
        }
        if (++a->pos < a->total)
            return 1;
        if (a->kind == M17L_ADIAG_C1600)
            a->rec_blocks += a->rec_blocks & 1u; /* the take now ends on a whole frame (with silence) */
        a->state = M17L_ADIAG_READY;
        a->pos = a->total = 0;
        return 0;
    }
    /* Two passes, one encoder at a time, so the 3200 and 1600 encoders may share memory (the radio's union):
     *   pass 1, steps 0 .. rec+1:   3200, one frame a block; block rec+1 (zeros) flushes the look-ahead
     *   pass 2, steps rec+2 .. :    1600 in halves; half 0 writes a frame (the previous one's bits) */
    int16_t *pcm = a->work;
    uint32_t span = a->rec_blocks + 2u;
    int pass2 = a->pos >= span;
    uint32_t k = pass2 ? a->pos - span : a->pos;
    if (k < a->rec_blocks) {
        const uint8_t *src = a->pool + k * M17L_ADIAG_BLOCK;
        for (unsigned i = 0; i < M17L_ADIAG_BLOCK; i++)
            pcm[i] = m17l_adiag_alaw_dec(src[i]);
    } else {
        memset(pcm, 0, M17L_ADIAG_BLOCK * sizeof pcm[0]);
    }
    if (!pass2) {
        if (k == 0)
            c2fx_enc_init(a->codec.enc3200);
        if (k <= a->rec_blocks)
            c2fx_encode(a->codec.enc3200, pcm, a->pool + off3200(a) + k * 8u, a->codec.scratch);
    } else {
        uint8_t bits[8];
        if (k == 0)
            c2x1600_enc_init(a->codec.enc1600);
        c2x1600_encode_half(a->codec.enc1600, pcm, bits, a->codec.scratch);
        if ((k & 1u) == 0)
            memcpy(a->pool + off1600(a) + (k / 2u) * 8u, bits, 8);
    }
    a->pos++;
    if (a->pos < a->total)
        return 1;
    a->state = M17L_ADIAG_READY;
    a->pos = a->total = 0;
    return 0;
}

int m17l_adiag_play_start(m17l_adiag_t *a, m17l_adiag_play_t what)
{
    return m17l_adiag_play_start_opt(a, what, 0u);
}

int m17l_adiag_play_start_opt(m17l_adiag_t *a, m17l_adiag_play_t what, unsigned flags)
{
    if (a == NULL || (unsigned)what > (unsigned)M17L_ADIAG_PLAY_1600 || (flags & ~(unsigned)(M17L_ADIAG_PF_SKIP_FIRST | M17L_ADIAG_PF_NEUTRAL_FIRST)) != 0 ||
        flags == (M17L_ADIAG_PF_SKIP_FIRST | M17L_ADIAG_PF_NEUTRAL_FIRST))
        return -(int)M17L_ADIAG_E_ARG;
    if (a->state != M17L_ADIAG_READY)
        return -(int)M17L_ADIAG_E_STATE;
    if ((what == M17L_ADIAG_PLAY_ORIGINAL && orig_bytes(a->kind) == 0u) || (what == M17L_ADIAG_PLAY_3200 && !has3200(a->kind)) ||
        (what == M17L_ADIAG_PLAY_1600 && !has1600(a->kind)))
        return -(int)M17L_ADIAG_E_ARG;
    a->play = (uint8_t)what;
    a->pflags = (uint8_t)(what == M17L_ADIAG_PLAY_1600 ? flags : 0u);
    a->pos = 0;
    a->out_peak = 0;
    a->out_clip = 0;
    a->warn &= (uint8_t)~M17L_ADIAG_W_OUT_CLIP;
    if (what == M17L_ADIAG_PLAY_ORIGINAL) {
        a->total = a->rec_blocks * M17L_ADIAG_BLOCK;
    } else if (what == M17L_ADIAG_PLAY_3200) {
        c2fx_dec_init(a->codec.dec3200);
        a->total = (a->rec_blocks + 1u + 1u) * M17L_ADIAG_BLOCK;   /* frames + the decoder's flush block */
    } else {
        c2x1600_dec_init(a->codec.dec1600);
        a->total = (a->rec_blocks + 2u + 1u) * M17L_ADIAG_BLOCK;   /* (frames x 2 halves) + the flush half */
    }
    a->state = M17L_ADIAG_PLAYING;
    return 0;
}

int m17l_adiag_play_block(m17l_adiag_t *a, int16_t out[M17L_ADIAG_BLOCK])
{
    if (a == NULL || out == NULL)
        return -(int)M17L_ADIAG_E_ARG;
    if (a->state != M17L_ADIAG_PLAYING) {
        memset(out, 0, M17L_ADIAG_BLOCK * sizeof out[0]);
        return a->state == M17L_ADIAG_READY ? 0 : -(int)M17L_ADIAG_E_STATE;
    }
    if (a->pos >= a->total) {
        memset(out, 0, M17L_ADIAG_BLOCK * sizeof out[0]);
        a->state = M17L_ADIAG_READY;
        a->cycles++;
        return 0;
    }
    uint32_t k = a->pos / M17L_ADIAG_BLOCK;
    uint32_t last = a->total / M17L_ADIAG_BLOCK - 1u;
    if (a->play == M17L_ADIAG_PLAY_ORIGINAL && has_pcm(a->kind)) {
        const uint8_t *src = a->pool + k * 2u * M17L_ADIAG_BLOCK;
        for (unsigned i = 0; i < M17L_ADIAG_BLOCK; i++)
            out[i] = (int16_t)(uint16_t)((uint16_t)src[2u * i] | ((uint16_t)src[2u * i + 1u] << 8));
    } else if (a->play == M17L_ADIAG_PLAY_ORIGINAL) {
        const uint8_t *src = a->pool + k * M17L_ADIAG_BLOCK;
        for (unsigned i = 0; i < M17L_ADIAG_BLOCK; i++)
            out[i] = m17l_adiag_alaw_dec(src[i]);
    } else if (a->play == M17L_ADIAG_PLAY_3200) {
        if (k < last)
            c2fx_decode(a->codec.dec3200, a->pool + off3200(a) + k * 8u, out, a->codec.scratch);
        else
            c2fx_dec_flush(a->codec.dec3200, out);
    } else if ((a->pflags & M17L_ADIAG_PF_SKIP_FIRST) != 0u && k < 2u) {
        memset(out, 0, M17L_ADIAG_BLOCK * sizeof out[0]);   /* frame 0 (the placeholder) is not decoded */
    } else {
        /* the encoder's silence frame after warm-up, for frame 0 with M17L_ADIAG_PF_NEUTRAL_FIRST */
        static const uint8_t neutral1600[8] = {0x00, 0x00, 0x00, 0x00, 0x25, 0x75, 0xdd, 0xf2};
        const uint8_t *bits = (a->pflags & M17L_ADIAG_PF_NEUTRAL_FIRST) != 0u && k < 2u ? neutral1600 :
                              a->pool + off1600(a) + (k / 2u) * 8u;
        if (k < last)
            c2x1600_decode_half(a->codec.dec1600, bits, out, a->codec.scratch);
        else
            c2x1600_dec_flush(a->codec.dec1600, out);
    }
    uint32_t clipped = 0;
    uint16_t p = block_peak(out, &clipped);
    for (unsigned i = 0; i < M17L_ADIAG_BLOCK; i++)
        if (out[i] == 32767 || out[i] <= -32767)
            a->out_clip++;
    if (p > a->out_peak)
        a->out_peak = p;
    if (a->out_clip)
        a->warn |= M17L_ADIAG_W_OUT_CLIP;
    a->lv.peak_db10 = peak_db10(p);
    a->pos += M17L_ADIAG_BLOCK;
    return 1;
}

void m17l_adiag_cancel(m17l_adiag_t *a)
{
    if (a == NULL || a->state == M17L_ADIAG_OFF)
        return;
    if (a->state == M17L_ADIAG_PLAYING) {
        a->state = M17L_ADIAG_READY;
        a->pos = a->total = 0;
        return;
    }
    if (a->state == M17L_ADIAG_READY || a->state == M17L_ADIAG_IDLE)
        return;
    clear_take(a);
    a->state = M17L_ADIAG_IDLE;
    a->err = M17L_ADIAG_E_NONE;
}

void m17l_adiag_status(const m17l_adiag_t *a, m17l_adiag_status_t *st)
{
    if (st == NULL)
        return;
    memset(st, 0, sizeof *st);
    if (a == NULL)
        return;
    st->state = a->state;
    st->err = a->err;
    st->play = a->play;
    st->kind = a->kind;
    st->warn = a->warn;
    st->rec_samples = a->rec_blocks * M17L_ADIAG_BLOCK;
    st->cap_samples = a->cap_blocks * M17L_ADIAG_BLOCK;
    st->pos = a->pos;
    st->total = a->total;
    st->clip_samples = a->clip;
    st->raw_clip_samples = a->raw_clip;
    st->out_clip_samples = a->out_clip;
    st->take_rms_db10 = a->rec_blocks ? m17l_adiag_db10(a->e_sum / a->rec_blocks) : M17L_ADIAG_DB10_NONE;
    st->take_peak_db10 = a->rec_blocks ? peak_db10(a->peak) : M17L_ADIAG_DB10_NONE;
    st->out_peak_db10 = a->out_peak ? peak_db10(a->out_peak) : M17L_ADIAG_DB10_NONE;
    st->lv = a->lv;
    st->cycles = a->cycles;
}

#endif /* M17L_AUDIO_DIAG */
