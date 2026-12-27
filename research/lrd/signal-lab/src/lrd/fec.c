/* SPDX-License-Identifier: MIT */
/* Decoders for the LRD signal laboratory. LLR > 0 means bit 0. Host code: float metrics; vit_i8 is the fixed-point form a radio would run. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

static int par(unsigned x) { return __builtin_parity(x); }

/* rate 1/n convolutional code, constraint length K, T information bits (tail included when !tb).
 * State = last K-1 inputs, newest in the top bit. tb: tail-biting by walking around the circle once more on each side. */
int vit(const float *llr, int T, int n, int K, const int *gen, int tb, uint8_t *out)
{
    const int S = 1 << (K - 1), wrap = tb ? (T < 8 * K ? T : 8 * K) : 0, N = T + 2 * wrap;
    float *m = malloc(sizeof(float) * 2 * S), *a = m, *b = m + S, bm[256];
    uint8_t *tr = malloc((size_t)N * S), *sg = malloc(2 * S);
    for (int t = 0; t < S; t++)
        for (int x = 0; x < 2; x++) {
            unsigned r = ((unsigned)(t >> (K - 2)) << (K - 1)) | (((t << 1) & (S - 1)) | x);
            unsigned o = 0;
            for (int j = 0; j < n; j++) o |= (unsigned)par(r & gen[j]) << j;
            sg[2 * t + x] = o;
        }
    for (int i = 0; i < S; i++) a[i] = tb || i == 0 ? 0.f : -1e30f;
    for (int k = 0; k < N; k++) {
        const float *l = llr + (size_t)((k - wrap + T) % T) * n;
        for (int o = 0; o < 1 << n; o++) {
            float s = 0;
            for (int j = 0; j < n; j++) s += o >> j & 1 ? -l[j] : l[j];
            bm[o] = s;
        }
        uint8_t *q = tr + (size_t)k * S;
        for (int t = 0; t < S; t++) {
            int p = (t << 1) & (S - 1);
            float u = a[p] + bm[sg[2 * t]], v = a[p | 1] + bm[sg[2 * t + 1]];
            q[t] = v > u;
            b[t] = v > u ? v : u;
        }
        float *c = a; a = b; b = c;
        if ((k & 63) == 63) { float mx = a[0]; for (int i = 1; i < S; i++) if (a[i] > mx) mx = a[i]; for (int i = 0; i < S; i++) a[i] -= mx; }
    }
    int s = 0;
    if (tb) for (int i = 1; i < S; i++) if (a[i] > a[s]) s = i;
    for (int k = N - 1; k >= 0; k--) {
        int at = k - wrap;
        if (at >= 0 && at < T) out[at] = s >> (K - 2);
        s = ((s << 1) & (S - 1)) | tr[(size_t)k * S + s];
    }
    free(m); free(tr); free(sg);
    return 0;
}

/* the same, zero-tailed, 8-bit input, 16-bit metrics, sliding traceback of D steps: S/8 * D bytes of path memory */
int vit_i8(const int8_t *llr, int T, int n, int K, const int *gen, int D, uint8_t *out)
{
    const int S = 1 << (K - 1), W = S / 8;
    int16_t *m = malloc(sizeof(int16_t) * 2 * S), *a = m, *b = m + S;
    uint8_t *tr = calloc((size_t)D * W, 1);
    for (int i = 0; i < S; i++) a[i] = i ? -16000 : 0;
    for (int k = 0; k < T; k++) {
        const int8_t *l = llr + (size_t)k * n;
        uint8_t *q = tr + (size_t)(k % D) * W;
        int best = -32768, bi = 0;
        memset(q, 0, W);
        for (int t = 0; t < S; t++) {
            int p = (t << 1) & (S - 1), u = a[p], v = a[p | 1];
            unsigned r = ((unsigned)(t >> (K - 2)) << (K - 1)) | p;
            for (int j = 0; j < n; j++) { u += par(r & gen[j]) ? -l[j] : l[j]; v += par((r | 1) & gen[j]) ? -l[j] : l[j]; }
            int w = v > u ? v : u;
            if (v > u) q[t >> 3] |= 1 << (t & 7);
            b[t] = w < -30000 ? -30000 : w;
            if (w > best) { best = w; bi = t; }
        }
        for (int i = 0; i < S; i++) { int w = b[i] - best; b[i] = w < -30000 ? -30000 : w; }
        int16_t *c = a; a = b; b = c;
        if (k >= D - 1 || k == T - 1) {
            int s = k == T - 1 ? 0 : bi, lo = k >= D - 1 ? k - D + 1 : 0;
            for (int i = k; i >= lo; i--) {
                if (i == lo || k == T - 1) out[i] = s >> (K - 2);
                s = ((s << 1) & (S - 1)) | (tr[(size_t)(i % D) * W + (s >> 3)] >> (s & 7) & 1);
            }
        }
    }
    free(m); free(tr);
    return 0;
}

/* CRC-aided successive cancellation list decoder. N = 2^m, frozen[N], crc of cl bits (poly without top bit, init all ones) over the
 * information bits before it. Returns 1 when a path passes the CRC. */
static float *PL; static uint8_t *PC; static int PN, PM;
static void f_(float *o, const float *x, int h) { for (int i = 0; i < h; i++) { float a = x[i], b = x[i + h]; float m = fminf(fabsf(a), fabsf(b)); o[i] = (a < 0) != (b < 0) ? -m : m; } }
static void g_(float *o, const float *x, const uint8_t *u, int h) { for (int i = 0; i < h; i++) o[i] = x[i + h] + (u[i] ? -x[i] : x[i]); }
unsigned crcb(const uint8_t *b, int n, int cl, unsigned poly)
{
    unsigned mask = cl == 32 ? 0xffffffffu : (1u << cl) - 1, r = mask;
    for (int i = 0; i < n; i++) { unsigned t = (r >> (cl - 1) & 1) ^ b[i]; r = (r << 1) & mask; if (t) r ^= poly; }
    return r;
}
int scl(const float *llr, int m, const uint8_t *frozen, int k, int cl, unsigned poly, int Lmax, uint8_t *out)
{
    const int N = 1 << m;
    PN = 2 * N; PM = m;
    PL = malloc(sizeof(float) * PN * 2 * Lmax); PC = malloc((size_t)2 * N * (m + 1) * 2 * Lmax);
    uint8_t *U = malloc((size_t)N * 2 * Lmax);
    float pm[128]; int L = 1, ok = 0;
    /* level d holds N>>d LLRs at offset PN - (2N>>d); partial sums per level: two halves */
    #define LV(l, d) (PL + (size_t)(l) * PN + PN - (2 * N >> (d)))
    #define CV(l, d) (PC + (size_t)(l) * 2 * N * (m + 1) + (size_t)(d) * 2 * N)
    memcpy(LV(0, 0), llr, sizeof(float) * N);
    pm[0] = 0;
    for (int i = 0; i < N; i++) {
        int d0 = i ? m - __builtin_ctz(i) : 1;
        for (int l = 0; l < L; l++) {
            if (i) { int h = N >> d0; g_(LV(l, d0), LV(l, d0 - 1), CV(l, d0), h); for (int d = d0 + 1; d <= m; d++) f_(LV(l, d), LV(l, d - 1), N >> d); }
            else for (int d = 1; d <= m; d++) f_(LV(l, d), LV(l, d - 1), N >> d);
        }
        if (frozen[i]) {
            for (int l = 0; l < L; l++) { float x = LV(l, m)[0]; if (x < 0) pm[l] -= x; U[(size_t)l * N + i] = 0; }
        } else {
            float c[256]; int id[256], n2 = 2 * L;
            for (int l = 0; l < L; l++) { float x = LV(l, m)[0]; c[2 * l] = pm[l] + (x < 0 ? -x : 0); c[2 * l + 1] = pm[l] + (x > 0 ? x : 0); }
            for (int j = 0; j < n2; j++) id[j] = j;
            int keep = n2 < Lmax ? n2 : Lmax;
            for (int a = 0; a < keep; a++) { int b = a; for (int j = a + 1; j < n2; j++) if (c[id[j]] < c[id[b]]) b = j; int t = id[a]; id[a] = id[b]; id[b] = t; }
            int use[128] = {0}, dst[256], fr[128], nf = 0;
            for (int a = 0; a < keep; a++) use[id[a] >> 1]++;
            for (int l = L; l < keep; l++) fr[nf++] = l;
            for (int l = 0; l < L; l++) if (!use[l]) fr[nf++] = l;
            int seen[128] = {0};
            float np[128];
            for (int a = 0; a < keep; a++) {
                int l = id[a] >> 1;
                if (!seen[l]) { seen[l] = 1; dst[a] = l; }
                else {
                    int t = fr[--nf]; dst[a] = t;
                    memcpy(PL + (size_t)t * PN, PL + (size_t)l * PN, sizeof(float) * PN);
                    memcpy(PC + (size_t)t * 2 * N * (m + 1), PC + (size_t)l * 2 * N * (m + 1), (size_t)2 * N * (m + 1));
                    memcpy(U + (size_t)t * N, U + (size_t)l * N, i);
                }
            }
            for (int a = 0; a < keep; a++) { U[(size_t)dst[a] * N + i] = id[a] & 1; np[dst[a]] = c[id[a]]; }
            memcpy(pm, np, sizeof(float) * keep);
            L = keep;
        }
        for (int l = 0; l < L; l++) {                    /* partial sums upwards: CV(l,d)[0..h) is the left part waiting at level d */
            uint8_t tmp[4096]; tmp[0] = U[(size_t)l * N + i];
            int h = 1, d = m, j = i;
            while (j & 1) { uint8_t *w = CV(l, d); for (int q = 0; q < h; q++) { uint8_t r = tmp[q]; tmp[q] = w[q] ^ r; tmp[q + h] = r; } h *= 2; d--; j >>= 1; }
            if (d) memcpy(CV(l, d), tmp, h);
        }
    }
    int best = -1, any = 0; float bm = 1e30f, am = 1e30f; uint8_t *v = malloc(k);
    for (int l = 0; l < L; l++) {
        int q = 0; for (int i = 0; i < N; i++) if (!frozen[i]) v[q++] = U[(size_t)l * N + i];
        unsigned r = 0; if (cl) { unsigned c = crcb(v, k - cl, cl, poly); for (int i = 0; i < cl; i++) r |= (c >> (cl - 1 - i) & 1) ^ v[k - cl + i]; }
        if (!r && pm[l] < bm) { bm = pm[l]; best = l; }
        if (pm[l] < am) { am = pm[l]; any = l; }
    }
    ok = best >= 0; if (!ok) best = any;
    { int q = 0; for (int i = 0; i < N; i++) if (!frozen[i]) out[q++] = U[(size_t)best * N + i]; }
    free(v); free(PL); free(PC); free(U);
    return ok;
}

/* LDPC, flooding sum-product (minsum = 0) or offset min-sum. Edges sorted by check: cp[m+1], vi[e]. Returns iterations used, or -1. */
int ldpc(const float *llr, int n, int m, const int *cp, const int *vi, int it, int minsum, uint8_t *hard)
{
    int e = cp[m];
    float *c2v = calloc(e, sizeof(float)), *tot = malloc(sizeof(float) * n);
    memcpy(tot, llr, sizeof(float) * n);
    int r = -1;
    for (int k = 0; k < it; k++) {                       /* layered */
        int bad = 0;
        for (int c = 0; c < m; c++) {
            float in[64]; int s = 0, d = cp[c + 1] - cp[c], h = 0;
            float m1 = 1e9f, m2 = 1e9f; int w = 0; double ph = 0;
            for (int j = 0; j < d; j++) {
                int v = vi[cp[c] + j]; h ^= tot[v] < 0;
                float x = tot[v] - c2v[cp[c] + j]; in[j] = x; s ^= x < 0; float a = fabsf(x);
                if (a < m1) { m2 = m1; m1 = a; w = j; } else if (a < m2) m2 = a;
                if (!minsum) { if (a < 1e-6f) a = 1e-6f; ph += -log(tanh(a / 2)); }
            }
            bad |= h;
            for (int j = 0; j < d; j++) {
                float a;
                if (minsum) { a = (j == w ? m2 : m1) - .4f; if (a < 0) a = 0; }
                else { float q = fabsf(in[j]); if (q < 1e-6f) q = 1e-6f; double p = ph + log(tanh(q / 2)); if (p < 1e-9) p = 1e-9; a = (float)-log(tanh(p / 2)); if (a > 30) a = 30; }
                float y = s ^ (in[j] < 0) ? -a : a;
                tot[vi[cp[c] + j]] = in[j] + y; c2v[cp[c] + j] = y;
            }
        }
        if (!bad) { r = k; break; }
    }
    for (int i = 0; i < n; i++) hard[i] = tot[i] < 0;
    free(c2v); free(tot);
    return r;
}
