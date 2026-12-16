// PR #12 review: localise the c2x1600 (fixed-point 1600) start-up click. HOST, SYNTHETIC inputs. Changes no codec code:
// variants only drop/replace input frames or copy decoder state between instances.
// build: see build_click.sh
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "c2fx.h"
#include "c2x1600.h"

#define NF 25                    /* 1 s of 1600 frames */
static c2fx_scratch_t sc;
static uint8_t bits[NF][8];

static void encode(const int16_t *x, int nframes)
{
    static c2x1600_enc_t e;
    c2x1600_enc_init(&e);
    uint8_t b[8];
    for (int f = 0; f < nframes; f++) {
        c2x1600_encode_half(&e, x + f * 320, b, &sc);
        memcpy(bits[f], b, 8);       /* half 0 emits the previous frame (f == 0: the encoder's zero-index frame) */
        c2x1600_encode_half(&e, x + f * 320 + 160, b, &sc);
    }
}

static void decode(c2x1600_dec_t *d, int first, int nframes, int16_t *out)
{
    for (int f = first; f < nframes; f++) {
        c2x1600_decode_half(d, bits[f], out + (f - first) * 320, &sc);
        c2x1600_decode_half(d, NULL, out + (f - first) * 320 + 160, &sc);
    }
}

static void report(const char *name, const int16_t *y, int n)
{
    printf("%-44s", name);
    for (int s = 0; s < 8; s++) {          /* peak per 10 ms over the first 80 ms */
        int p = 0;
        for (int i = s * 80; i < s * 80 + 80 && i < n; i++) p = abs(y[i]) > p ? abs(y[i]) : p;
        printf(" %5d", p);
    }
    int p = 0; double e = 0; int m = 0;
    for (int i = 4000; i < n; i++) { p = abs(y[i]) > p ? abs(y[i]) : p; e += (double)y[i] * y[i]; m++; }
    printf(" | steady(0.5-1s) peak %5d rms %.1f\n", p, sqrt(e / (m ? m : 1)));
}

int main(void)
{
    static int16_t x[NF * 320], y[NF * 320];
    static c2x1600_dec_t d, d2;
    const char *in[] = {"zeros", "sine 500Hz -20dBFS", "sine 500Hz -6dBFS"};
    double amp[] = {0, 3277, 16384};
    printf("peak |x| per 10 ms block, first 80 ms (fresh decoder on bits from a fresh encoder)\n");
    for (int t = 0; t < 3; t++) {
        for (int i = 0; i < NF * 320; i++) x[i] = (int16_t)lrint(amp[t] * sin(2 * M_PI * 500 * i / 8000.0));
        encode(x, NF);
        printf("-- input %s; frame0 bits = %02x%02x%02x%02x%02x%02x%02x%02x\n", in[t], bits[0][0], bits[0][1], bits[0][2],
               bits[0][3], bits[0][4], bits[0][5], bits[0][6], bits[0][7]);
        memset(y, 0, sizeof y);
        c2x1600_dec_init(&d); decode(&d, 0, NF, y); report("A as-is (frame0 = encoder zero frame)", y, NF * 320);
        memset(y, 0, sizeof y);
        c2x1600_dec_init(&d); decode(&d, 1, NF, y); report("B skip encoder's frame0", y, (NF - 1) * 320);
        /* C: prime: decode frame1 once into a throwaway decoder, copy its 'front' (prev LSP/energy/voicing) only */
        memset(y, 0, sizeof y);
        c2x1600_dec_init(&d2); { int16_t t2[320]; c2x1600_decode_half(&d2, bits[1], t2, &sc); c2x1600_decode_half(&d2, NULL, t2 + 160, &sc); }
        c2x1600_dec_init(&d); d.front = d2.front; decode(&d, 1, NF, y); report("C skip f0 + front primed (no startup interp)", y, (NF - 1) * 320);
        /* D: skip f0, prime the synthesis state (fx: OLA, phase, bg) but keep startup front */
        memset(y, 0, sizeof y);
        c2x1600_dec_init(&d); d.fx = d2.fx; decode(&d, 1, NF, y); report("D skip f0 + fx primed (startup front kept)", y, (NF - 1) * 320);
        /* E: zero frame decoded with a primed front (is the zero-index frame itself loud?) */
        memset(y, 0, sizeof y);
        c2x1600_dec_init(&d); d.front = d2.front; decode(&d, 0, NF, y); report("E as-is but front primed", y, NF * 320);
    }
    return 0;
}
