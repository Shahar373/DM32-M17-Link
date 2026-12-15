/* SPDX-License-Identifier: MIT
 * Phase 17A isolated AES-256-CTR benchmark (HOST ONLY, research).
 * - Known-answer tests from published standards (FIPS 197 Appendix C.3, NIST SP 800-38A F.5.5/F.5.6).
 * - "xcheck": reads "key ctr plaintext" hex lines on stdin, prints the ciphertext (compared with pyca/cryptography
 *   by run_host.sh) - synthetic data only.
 * - "bench": timing of key setup and of CTR over synthetic buffers.
 * No radio frame, packet layout or transport is modelled here. The key is a published test key or a synthetic
 * pattern; no production key exists. */
#define _POSIX_C_SOURCE 199309L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <math.h>
#include "adapter.h"

static int hex2bin(const char *h, uint8_t *b, size_t max)
{
    size_t n = strlen(h), i;
    if (n % 2 || n / 2 > max) return -1;
    for (i = 0; i < n / 2; i++) { unsigned v; if (sscanf(h + 2 * i, "%2x", &v) != 1) return -1; b[i] = (uint8_t)v; }
    return (int)(n / 2);
}
static void pr(const uint8_t *b, size_t n) { size_t i; for (i = 0; i < n; i++) printf("%02x", b[i]); }

static int kat(void)
{
    /* FIPS 197 (2001; upd1 2023) Appendix C.3, AES-256 single block. CTR with an all-zero plaintext gives
     * E(K, counter block), so the counter block is set to the FIPS 197 plaintext. */
    static const char *k1 = "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f";
    static const char *p1 = "00112233445566778899aabbccddeeff";
    static const char *c1 = "8ea2b7ca516745bfeafc49904b496089";
    /* NIST SP 800-38A (2001) F.5.5 CTR-AES256.Encrypt and F.5.6 CTR-AES256.Decrypt */
    static const char *k2 = "603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4";
    static const char *ic = "f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff";
    static const char *pt = "6bc1bee22e409f96e93d7e117393172aae2d8a571e03ac9c9eb76fac45af8e51"
                            "30c81c46a35ce411e5fbc1191a0a52eff69f2445df4f9b17ad2b417be66c3710";
    static const char *ct = "601ec313775789a5b7a7f504bbf3d228f443e3ca4d62b59aca84e990cacaf5c5"
                            "2b0930daa23de94ce87017ba2d84988ddfc9c58db67aada613c2dd08457941a6";
    uint8_t key[32], ctr[16], in[64], exp[64], out[64], zero[16] = {0};
    int fails = 0, n;

    hex2bin(k1, key, 32); hex2bin(p1, ctr, 16); hex2bin(c1, exp, 16);
    if (p17a_init(key) || p17a_ctr(ctr, zero, out, 16) || memcmp(out, exp, 16)) { printf("FAIL fips197-c3\n"); fails++; }
    else printf("PASS fips197-c3 (AES-256 block)\n");

    hex2bin(k2, key, 32); hex2bin(ic, ctr, 16); n = hex2bin(pt, in, 64); hex2bin(ct, exp, 64);
    if (p17a_init(key) || p17a_ctr(ctr, in, out, (size_t)n) || memcmp(out, exp, 64)) { printf("FAIL sp800-38a-f55\n"); fails++; }
    else printf("PASS sp800-38a-f55 (CTR-AES256 encrypt, 4 blocks)\n");
    if (p17a_ctr(ctr, exp, out, 64) || memcmp(out, in, 64)) { printf("FAIL sp800-38a-f56\n"); fails++; }
    else printf("PASS sp800-38a-f56 (CTR-AES256 decrypt, 4 blocks)\n");
    /* partial final block: first 37 bytes must equal the first 37 bytes of the full-vector result */
    if (p17a_ctr(ctr, in, out, 37) || memcmp(out, exp, 37)) { printf("FAIL partial-37\n"); fails++; }
    else printf("PASS partial-block (37 B prefix of F.5.5)\n");
    /* in place */
    memcpy(out, in, 64);
    if (p17a_ctr(ctr, out, out, 64) || memcmp(out, exp, 64)) { printf("FAIL in-place\n"); fails++; }
    else printf("PASS in-place\n");
    /* each call starts from its own counter: two calls give the same result (no hidden state carried over) */
    if (p17a_ctr(ctr, in, out, 16) || p17a_ctr(ctr, in, out, 16) || memcmp(out, exp, 16)) { printf("FAIL restart\n"); fails++; }
    else printf("PASS counter restart per call\n");
    /* length preservation is structural: CTR output length == input length (no padding) */
    p17a_wipe();
    printf("%s KAT %s (%d failure(s))\n", p17a_lib_name(), fails ? "FAILED" : "OK", fails);
    return fails;
}

static int xcheck(void)
{
    char line[4096], *k, *c, *p;
    static uint8_t key[32], ctr[16], in[1024], out[1024];
    while (fgets(line, sizeof line, stdin)) {
        int n;
        k = strtok(line, " \r\n"); c = strtok(NULL, " \r\n"); p = strtok(NULL, " \r\n");
        if (!k || !c) continue;
        if (hex2bin(k, key, 32) != 32 || hex2bin(c, ctr, 16) != 16) return 2;
        n = p ? hex2bin(p, in, sizeof in) : 0;
        if (n < 0) return 2;
        if (p17a_init(key)) return 3;
        if (p17a_ctr(ctr, in, out, (size_t)n)) { printf("REFUSED\n"); continue; }
        pr(out, (size_t)n); printf("\n");
    }
    p17a_wipe();
    return 0;
}

static double now_ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e9 + t.tv_nsec; }
static int cmpd(const void *a, const void *b) { double x = *(const double *)a, y = *(const double *)b; return (x > y) - (x < y); }

static void stats(const char *what, size_t len, double *v, int reps)
{
    double mean = 0, sd = 0; int i;
    for (i = 0; i < reps; i++) mean += v[i];
    mean /= reps;
    for (i = 0; i < reps; i++) sd += (v[i] - mean) * (v[i] - mean);
    sd = sqrt(sd / (reps > 1 ? reps - 1 : 1));
    qsort(v, (size_t)reps, sizeof *v, cmpd);
    printf("%s,%s,%zu,%d,%.1f,%.1f,%.1f,%.1f,%.2f,%.3f\n", p17a_lib_name(), what, len, reps, v[0], v[reps / 2],
           v[reps - 1], mean, mean > 0 ? 100.0 * sd / mean : 0.0, len ? v[reps / 2] / (double)len : 0.0);
}

static volatile uint8_t sink;

static int bench(int reps)
{
    static const size_t lens[] = { 16, 112, 823, 4096 };   /* one block; 112 B (largest VD message); 823 B (largest
                                                              M17 packet data); 4 KiB generic */
    static uint8_t buf[4096];
    uint8_t key[32], ctr[16];
    double *v = malloc(sizeof(double) * (size_t)reps);
    size_t i, li; int r;
    if (!v) return 1;
    for (i = 0; i < 32; i++) key[i] = (uint8_t)(0xA5 ^ (i * 7));   /* synthetic pattern, not a key */
    for (i = 0; i < 16; i++) ctr[i] = (uint8_t)i;
    for (i = 0; i < sizeof buf; i++) buf[i] = (uint8_t)(i * 31);
    printf("lib,op,len_bytes,reps,min_ns,median_ns,max_ns,mean_ns,cv_pct,median_ns_per_byte\n");
    for (r = 0; r < 100; r++) p17a_init(key);                     /* warm-up */
    for (r = 0; r < reps; r++) {                                  /* key setup: 1000 per sample, ns per setup */
        double t0 = now_ns(); int j;
        for (j = 0; j < 1000; j++) { key[0] = (uint8_t)j; p17a_init(key); }
        v[r] = (now_ns() - t0) / 1000.0;
    }
    stats("key_setup", 0, v, reps);
    p17a_init(key);
    for (li = 0; li < sizeof lens / sizeof lens[0]; li++) {
        size_t len = lens[li]; int iters = (int)(400000 / len) + 1;
        for (r = 0; r < 50; r++) p17a_ctr(ctr, buf, buf, len);
        for (r = 0; r < reps; r++) {
            double t0 = now_ns(); int j;
            for (j = 0; j < iters; j++) p17a_ctr(ctr, buf, buf, len);
            v[r] = (now_ns() - t0) / iters;
        }
        sink = buf[0];
        stats("ctr", len, v, reps);
    }
    p17a_wipe();
    free(v);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc > 1 && !strcmp(argv[1], "kat")) return kat();
    if (argc > 1 && !strcmp(argv[1], "xcheck")) return xcheck();
    if (argc > 1 && !strcmp(argv[1], "bench")) return bench(argc > 2 ? atoi(argv[2]) : 31);
    if (argc > 1 && !strcmp(argv[1], "info")) { printf("%s ctx_bytes=%zu\n", p17a_lib_name(), p17a_ctx_size); return 0; }
    fprintf(stderr, "usage: %s kat|xcheck|bench [reps]|info\n", argv[0]);
    return 2;
}
