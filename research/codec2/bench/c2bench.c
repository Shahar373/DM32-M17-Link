// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
//
// Phase 5A research bench (host only, never shipped): encode or decode raw 8 kHz s16le PCM with
//   ref  the reference Codec 2 (LGPL-2.1, linked statically into this local research tool only)
//   fx   c2fx 1.0.0 (3200) or the c2x1600 prototype on c2fx's kernels (1600)
// and report the CPU time per frame.
//
//   c2bench enc ref|fx 3200|1600 in.raw out.bit [--json]
//   c2bench dec ref|fx 3200|1600 in.bit out.raw [--json]
#include <codec2/codec2.h>

#include "c2fx.h"
#include "c2x1600.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static double now_ns(void)
{
    struct timespec t;

    clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &t);
    return t.tv_sec * 1e9 + t.tv_nsec;
}

static void die(const char *m)
{
    fprintf(stderr, "c2bench: %s\n", m);
    exit(2);
}

int main(int argc, char **argv)
{
    if (argc < 6) die("usage: c2bench enc|dec ref|fx 3200|1600 in out [--json]");
    int enc = !strcmp(argv[1], "enc"), ref = !strcmp(argv[2], "ref"), mode = atoi(argv[3]);
    int json = argc > 6 && !strcmp(argv[6], "--json");
    if (mode != 3200 && mode != 1600) die("mode must be 3200 or 1600");
    FILE *fi = fopen(argv[4], "rb"), *fo = fopen(argv[5], "wb");
    if (!fi || !fo) die("cannot open a file");

    int nsam = mode == 3200 ? 160 : 320, nbyt = 8;
    struct CODEC2 *c2 = NULL;
    c2fx_dec_t fxd;
    c2fx_enc_t fxe;
    c2x1600_dec_t xd;
    c2x1600_enc_t xe;
    static c2fx_scratch_t scratch;

    if (ref) {
        c2 = codec2_create(mode == 3200 ? CODEC2_MODE_3200 : CODEC2_MODE_1600);
        if (codec2_samples_per_frame(c2) != nsam || codec2_bytes_per_frame(c2) != nbyt) die("frame size");
    } else if (mode == 3200) {
        c2fx_dec_init(&fxd);
        c2fx_enc_init(&fxe);
    } else {
        c2x1600_dec_init(&xd);
        c2x1600_enc_init(&xe);
    }

    short pcm[320];
    unsigned char bits[8];
    double tmin = 1e18, tmax = 0, tsum = 0;
    long frames = 0;
    for (;;) {
        size_t got = enc ? fread(pcm, 2, (size_t)nsam, fi) : fread(bits, 1, (size_t)nbyt, fi);
        if (got != (size_t)(enc ? nsam : nbyt)) break;
        double t0 = now_ns();
        if (ref) {
            if (enc) codec2_encode(c2, bits, pcm); else codec2_decode(c2, pcm, bits);
        } else if (mode == 3200) {
            if (enc) c2fx_encode(&fxe, pcm, bits, &scratch); else c2fx_decode(&fxd, bits, pcm, &scratch);
        } else {
            if (enc) c2x1600_encode(&xe, pcm, bits, &scratch); else c2x1600_decode(&xd, bits, pcm, &scratch);
        }
        double dt = now_ns() - t0;
        if (dt < tmin) tmin = dt;
        if (dt > tmax) tmax = dt;
        tsum += dt;
        frames++;
        if (enc) fwrite(bits, 1, (size_t)nbyt, fo); else fwrite(pcm, 2, (size_t)nsam, fo);
    }
    fclose(fi);
    fclose(fo);
    if (c2) codec2_destroy(c2);
    double fms = nsam / 8.0;
    if (json)
        printf("{\"op\":\"%s\",\"codec\":\"%s\",\"mode\":%d,\"frames\":%ld,\"frame_ms\":%.0f,"
               "\"host_us_avg\":%.2f,\"host_us_min\":%.2f,\"host_us_max\":%.2f}\n",
               argv[1], argv[2], mode, frames, fms, frames ? tsum / frames / 1e3 : 0, tmin / 1e3, tmax / 1e3);
    else
        fprintf(stderr, "%s %s %d: %ld frames, %.2f us/frame avg (host)\n", argv[1], argv[2], mode, frames,
                frames ? tsum / frames / 1e3 : 0);
    return 0;
}
