// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
//
// Phase 22A.7 native benchmark (HOST-x86 only; says nothing about the radio's CPU).
//   al_bench <in.s16 8 kHz mono> <repeats> [--json]
// For each available implementation (fx, ref) and mode (3200, 1600): initialisation time, per-frame encode and decode
// time over <repeats> passes (CLOCK_MONOTONIC), heap bytes requested (malloc counter, Linux --wrap), and stack high
// water of encode and decode measured on a painted pthread stack.
#define _GNU_SOURCE
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct al_codec al_codec;
al_codec *al_open(int impl, int mode);
int al_samples_per_frame(const al_codec *c);
int al_encode(al_codec *c, const int16_t *pcm, uint8_t *bits);
int al_decode(al_codec *c, const uint8_t *bits, int16_t *pcm);
void al_close(al_codec *c);
int al_has_ref(void);
int al_state_bytes(int mode, int which);

/* ---- heap counter (link with -Wl,--wrap=malloc,--wrap=calloc,--wrap=free,--wrap=realloc) ---- */
#ifdef AL_WRAP_MALLOC
void *__real_malloc(size_t);
void *__real_calloc(size_t, size_t);
void *__real_realloc(void *, size_t);
void __real_free(void *);
static size_t heap_now, heap_peak, heap_calls;
typedef struct { size_t n; size_t pad; } hdr;
void *__wrap_malloc(size_t n)
{
    hdr *h = __real_malloc(sizeof(hdr) + n);
    if (!h) return NULL;
    h->n = n; heap_now += n; heap_calls++;
    if (heap_now > heap_peak) heap_peak = heap_now;
    return h + 1;
}
void *__wrap_calloc(size_t a, size_t b)
{
    void *p = __wrap_malloc(a * b);
    if (p) memset(p, 0, a * b);
    return p;
}
void __wrap_free(void *p)
{
    if (!p) return;
    hdr *h = (hdr *)p - 1;
    heap_now -= h->n;
    __real_free(h);
}
void *__wrap_realloc(void *p, size_t n)
{
    if (!p) return __wrap_malloc(n);
    hdr *h = (hdr *)p - 1;
    void *q = __wrap_malloc(n);
    if (q) { memcpy(q, p, h->n < n ? h->n : n); __wrap_free(p); }
    return q;
}
#define HEAP_RESET() (heap_now = 0, heap_peak = 0, heap_calls = 0)
#else
static size_t heap_peak, heap_calls;
#define HEAP_RESET() ((void)0)
#endif

static double now_ns(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e9 + t.tv_nsec;
}

static int cmpd(const void *a, const void *b)
{
    double x = *(const double *)a, y = *(const double *)b;
    return x < y ? -1 : x > y;
}

static void stats(FILE *o, const char *name, double *v, size_t n, int last)
{
    double s = 0;
    for (size_t i = 0; i < n; i++) s += v[i];
    qsort(v, n, sizeof(double), cmpd);
#define PCT(p) v[(size_t)((p) * (n - 1) + 0.5)]
    fprintf(o, "      \"%s\": {\"n\": %zu, \"mean_us\": %.3f, \"median_us\": %.3f, \"p95_us\": %.3f, \"p99_us\": %.3f, "
               "\"max_us\": %.3f, \"min_us\": %.3f}%s\n",
            name, n, s / n / 1e3, PCT(0.5) / 1e3, PCT(0.95) / 1e3, PCT(0.99) / 1e3, v[n - 1] / 1e3, v[0] / 1e3,
            last ? "" : ",");
}

/* ---- stack high water on a painted thread stack ---- */
#define STK (256 * 1024)
typedef struct { int impl, mode, enc; const int16_t *pcm; size_t frames; } job;
static void *run_job(void *arg)
{
    job *j = arg;
    al_codec *c = al_open(j->impl, j->mode);
    int spf = al_samples_per_frame(c);
    uint8_t bits[8];
    int16_t out[320];
    for (size_t f = 0; f < j->frames; f++) {
        al_encode(c, j->pcm + f * spf, bits);
        if (!j->enc) al_decode(c, bits, out);
    }
    al_close(c);
    return NULL;
}
static unsigned char stack_mem[STK] __attribute__((aligned(4096)));
static long stack_used(job *j)
{
    unsigned char *mem = stack_mem;   /* static: not counted by the heap counter, never freed */
    memset(mem, 0xA5, STK);
    pthread_attr_t a;
    pthread_attr_init(&a);
    pthread_attr_setstack(&a, mem, STK);
    pthread_t t;
    if (pthread_create(&t, &a, run_job, j)) return -1;
    pthread_join(t, NULL);
    pthread_attr_destroy(&a);
    size_t i = 0;
    while (i < STK && mem[i] == 0xA5) i++;
    return (long)(STK - i);
}

int main(int argc, char **argv)
{
    if (argc < 3) { fprintf(stderr, "usage: al_bench in.s16 repeats\n"); return 2; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { fprintf(stderr, "al_bench: cannot open input\n"); return 2; }
    fseek(f, 0, SEEK_END);
    size_t n = (size_t)ftell(f) / 2;
    fseek(f, 0, SEEK_SET);
    int16_t *pcm = malloc(n * 2 + 640 * 2);
    if (fread(pcm, 2, n, f) != n) { fprintf(stderr, "al_bench: short read\n"); return 2; }
    fclose(f);
    int reps = atoi(argv[2]);
    if (reps < 1) reps = 1;

    FILE *o = stdout;
    fprintf(o, "{\n  \"category\": \"HOST-x86\",\n  \"input_samples\": %zu,\n  \"repeats\": %d,\n  \"heap_counter\": %s,\n  \"results\": [\n",
            n, reps,
#ifdef AL_WRAP_MALLOC
            "true"
#else
            "false"
#endif
    );
    int first = 1;
    for (int impl = 0; impl <= 1; impl++) {
        if (impl == 1 && !al_has_ref()) continue;
        for (int mi = 0; mi < 2; mi++) {
            int mode = mi ? 1600 : 3200, spf = mode == 3200 ? 160 : 320;
            size_t frames = n / spf;
            if (!frames) continue;
            /* initialisation: 200 open/close pairs */
            double init[200];
            size_t ipk = 0;
            for (int k = 0; k < 200; k++) {
                HEAP_RESET();
                double t0 = now_ns();
                al_codec *c = al_open(impl, mode);
                init[k] = now_ns() - t0;
                if (heap_peak > ipk) ipk = heap_peak;
                al_close(c);
            }
            double *te = malloc(sizeof(double) * frames * reps), *td = malloc(sizeof(double) * frames * reps);
            uint8_t *bits = malloc(frames * 8);
            int16_t out[320];
            size_t k = 0, run_peak = 0;
            for (int r = 0; r < reps; r++) {
                HEAP_RESET();
                al_codec *c = al_open(impl, mode);
                for (size_t fr = 0; fr < frames; fr++) {
                    double t0 = now_ns();
                    al_encode(c, pcm + fr * spf, bits + fr * 8);
                    te[k] = now_ns() - t0;
                    t0 = now_ns();
                    al_decode(c, bits + fr * 8, out);
                    td[k] = now_ns() - t0;
                    k++;
                }
                if (heap_peak > run_peak) run_peak = heap_peak;
                al_close(c);
            }
            double *rt = malloc(sizeof(double) * k);
            for (size_t i = 0; i < k; i++) rt[i] = te[i] + td[i];
            job je = {impl, mode, 1, pcm, frames < 50 ? frames : 50}, jd = {impl, mode, 0, pcm, frames < 50 ? frames : 50};
            job j0 = {impl, mode, 1, pcm, 0};
            long s0 = stack_used(&j0), se = stack_used(&je), sd = stack_used(&jd);
            fprintf(o, "%s    {\n      \"impl\": \"%s\", \"mode\": %d, \"frame_ms\": %d, \"frames_per_pass\": %zu,\n", first ? "" : ",\n",
                    impl ? "ref" : "fx", mode, spf / 8, frames);
            first = 0;
            fprintf(o, "      \"heap_init_peak_bytes\": %zu, \"heap_run_peak_bytes\": %zu,\n", ipk, run_peak);
            fprintf(o, "      \"stack_baseline_bytes\": %ld, \"stack_encode_bytes\": %ld, \"stack_encode_plus_decode_bytes\": %ld,\n",
                    s0, se, sd);
            if (impl == 0)
                fprintf(o, "      \"state_bytes\": {\"encoder\": %d, \"decoder\": %d, \"scratch\": %d},\n",
                        al_state_bytes(mode, 0), al_state_bytes(mode, 1), al_state_bytes(mode, 2));
            fprintf(o, "      \"input_buffer_bytes\": %d, \"output_buffer_bytes\": %d, \"bits_per_frame_bytes\": 8,\n",
                    spf * 2, spf * 2);
            stats(o, "init", init, 200, 0);
            stats(o, "encode", te, k, 0);
            stats(o, "decode", td, k, 0);
            stats(o, "round_trip", rt, k, 1);
            fprintf(o, "    }");
            free(te); free(td); free(rt); free(bits);
        }
    }
    fprintf(o, "\n  ]\n}\n");
    free(pcm);
    (void)heap_calls;
    return 0;
}
