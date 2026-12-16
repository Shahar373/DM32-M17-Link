// SPDX-License-Identifier: MIT
// Phase 22C: Codec 2 start-up click study. HOST tool, SYNTHETIC inputs only (no radio, no microphone, no network).
// Encodes and decodes raw 8 kHz int16 PCM with the radio's fixed-point codecs (c2fx 1.0.0 at 3200, c2x1600 at 1600)
// exactly as the firmware calls them (20 ms calls; 1600 in halves). Changes no codec code: the decode variants only
// drop, replace or prepend whole input frames, or decode extra frames before the stream ("priming").
// Build: build_click_study.sh.  Driver: click_study.py.
//
//   click_study enc <3200|1600> in.raw out.bits         encode (int16 LE PCM -> 8-byte frames)
//   click_study dec <3200|1600> <variant> in.bits out.raw [neutral-hex]
//   click_study neutral <3200|1600> [warm_frames] [pick]  print the frame a fresh encoder emits for digital silence
//
// variants:
//   asis          decode every frame from frame 0 (what the diagnostic plays today)
//   skip0         output one frame of zeros, then decode from frame 1 (frame 0 dropped; timing kept)
//   neutral0      frame 0 replaced by the neutral silence frame (neutral-hex)
//   prime         decode 5 neutral silence frames first (output discarded), then the stream from frame 0
//   prime_skip0   prime, then one frame of zeros, then decode from frame 1
//   diag_lsp0     (1600 only) frame 0 = neutral frame with its LSP indices set to 0 (zero-frame LSPs only)
//   diag_nlsp     (1600 only) frame 0 = all-zero frame with the neutral frame's LSP indices (everything else zero)
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "c2fx.h"
#include "c2x1600.h"

static c2fx_scratch_t sc;

static int16_t *read_pcm(const char *p, long *n)
{
    FILE *f = fopen(p, "rb");
    if (!f) { perror(p); exit(2); }
    fseek(f, 0, SEEK_END); long b = ftell(f); fseek(f, 0, SEEK_SET);
    int16_t *x = calloc((size_t)b / 2 + 1, 2);
    *n = (long)fread(x, 2, (size_t)b / 2, f);
    fclose(f);
    return x;
}

static uint8_t *read_bits(const char *p, long *nf)
{
    FILE *f = fopen(p, "rb");
    if (!f) { perror(p); exit(2); }
    fseek(f, 0, SEEK_END); long b = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *x = malloc((size_t)b + 8);
    *nf = (long)fread(x, 8, (size_t)b / 8, f);
    fclose(f);
    return x;
}

/* encode n samples (whole frames; the driver pads) */
static long encode(int mode, const int16_t *x, long n, uint8_t *out)
{
    long nf = 0;
    if (mode == 3200) {
        static c2fx_enc_t e;
        c2fx_enc_init(&e);
        for (long i = 0; i + 160 <= n; i += 160) c2fx_encode(&e, x + i, out + 8 * nf++, &sc);
    } else {
        static c2x1600_enc_t e;
        c2x1600_enc_init(&e);
        for (long i = 0; i + 320 <= n; i += 320) {
            c2x1600_encode_half(&e, x + i, out + 8 * nf, &sc);       /* half 0 writes the (previous) frame */
            c2x1600_encode_half(&e, x + i + 160, out + 8 * nf, &sc); /* half 1 does not write */
            nf++;
        }
    }
    return nf;
}

static int spf(int mode) { return mode == 3200 ? 160 : 320; }

static c2fx_dec_t d32;
static c2x1600_dec_t d16;

static void dec_init(int mode) { if (mode == 3200) c2fx_dec_init(&d32); else c2x1600_dec_init(&d16); }

static void dec_frame(int mode, const uint8_t *b, int16_t *y)
{
    if (mode == 3200) c2fx_decode(&d32, b, y, &sc);
    else { c2x1600_decode_half(&d16, b, y, &sc); c2x1600_decode_half(&d16, NULL, y + 160, &sc); }
}

static void hex2bits(const char *h, uint8_t b[8])
{
    for (int i = 0; i < 8; i++) { unsigned v; sscanf(h + 2 * i, "%2x", &v); b[i] = (uint8_t)v; }
}

static void neutral_frame(int mode, int warm, int pick, uint8_t b[8])
{
    long n = (long)warm * spf(mode);
    int16_t *z = calloc((size_t)n, 2);
    uint8_t *o = malloc((size_t)warm * 8);
    encode(mode, z, n, o);
    memcpy(b, o + 8 * pick, 8);
    free(z); free(o);
}

int main(int argc, char **argv)
{
    if (argc < 3) { fprintf(stderr, "usage: see header\n"); return 2; }
    int mode = atoi(argv[2]);
    if (mode != 3200 && mode != 1600) { fprintf(stderr, "mode must be 3200 or 1600\n"); return 2; }
    if (!strcmp(argv[1], "neutral")) {
        int warm = argc > 3 ? atoi(argv[3]) : 25, pick = argc > 4 ? atoi(argv[4]) : 10;
        uint8_t b[8];
        neutral_frame(mode, warm, pick, b);
        for (int i = 0; i < 8; i++) printf("%02x", b[i]);
        printf("\n");
        return 0;
    }
    if (!strcmp(argv[1], "enc") && argc == 5) {
        long n; int16_t *x = read_pcm(argv[3], &n);
        uint8_t *o = malloc((size_t)(n / 160 + 2) * 8);
        long nf = encode(mode, x, n, o);
        FILE *f = fopen(argv[4], "wb"); fwrite(o, 8, (size_t)nf, f); fclose(f);
        return 0;
    }
    if (!strcmp(argv[1], "dec") && argc >= 6) {
        const char *v = argv[3];
        long nf; uint8_t *bits = read_bits(argv[4], &nf);
        uint8_t neu[8]; int have_neu = 0;
        if (argc > 6) { hex2bits(argv[6], neu); have_neu = 1; }
        else neutral_frame(mode, 25, 10, neu), have_neu = 1;
        int S = spf(mode);
        int16_t *y = calloc((size_t)(nf + 1) * S, 2), tmp[320];
        long w = 0;
        int first = 0;
        dec_init(mode);
        if (!strcmp(v, "prime") || !strcmp(v, "prime_skip0"))
            for (int k = 0; k < 5; k++) dec_frame(mode, neu, tmp);
        if (!strcmp(v, "skip0") || !strcmp(v, "prime_skip0")) { w += S; first = 1; }
        else if (!strcmp(v, "neutral0")) memcpy(bits, neu, 8);
        else if (!strcmp(v, "diag_lsp0") || !strcmp(v, "diag_nlsp")) {
            if (mode != 1600) { fprintf(stderr, "%s is 1600 only\n", v); return 2; }
            c2x1600_idx a, z;
            c2x1600_unpack(neu, &a);
            memset(&z, 0, sizeof z);
            if (!strcmp(v, "diag_lsp0")) memset(a.l, 0, sizeof a.l);
            else { memcpy(z.l, a.l, sizeof a.l); a = z; }
            c2x1600_pack(&a, bits);
        } else if (strcmp(v, "asis") && strcmp(v, "prime")) { fprintf(stderr, "unknown variant %s\n", v); return 2; }
        (void)have_neu;
        for (long k = first; k < nf; k++) { dec_frame(mode, bits + 8 * k, y + w); w += S; }
        FILE *f = fopen(argv[5], "wb"); fwrite(y, 2, (size_t)w, f); fclose(f);
        return 0;
    }
    fprintf(stderr, "bad arguments\n");
    return 2;
}
