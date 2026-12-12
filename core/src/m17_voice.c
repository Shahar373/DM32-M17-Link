/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors */
#if !defined(_WIN32) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE     /* dladdr, before any system header */
#endif
#include "m17link/voice.h"
#include <stdlib.h>
#include <string.h>
#include <math.h>
#ifdef _WIN32
#include <windows.h>
#define DLOPEN(p) ((void *)LoadLibraryA(p))
#define DLSYM(h, s) ((void *)GetProcAddress((HMODULE)(h), s))
#else
#include <dlfcn.h>
#define DLOPEN(p) dlopen(p, RTLD_NOW | RTLD_LOCAL)
#define DLSYM(h, s) dlsym(h, s)
#endif
#include <stdio.h>

struct CODEC2;
static struct {
    void *h;
    struct CODEC2 *(*create)(int);
    void (*destroy)(struct CODEC2 *);
    void (*encode)(struct CODEC2 *, unsigned char *, short *);
    void (*decode)(struct CODEC2 *, short *, const unsigned char *);
    int (*spf)(struct CODEC2 *);
    int (*bpf)(struct CODEC2 *);
    const char *err;
} c2;

struct m17_voice { struct CODEC2 *st; int bitrate, spf; uint8_t last[16]; int have_last, run; };

/* The directory of the module this code is linked into (m17link.dll / libm17link.so, the OnAir plugin, or the CLI),
 * with a trailing separator, so a Codec 2 library shipped next to it is found even when the process's own directory
 * (python.exe, OnAir.exe) is elsewhere. Empty if unknown. */
static void own_dir(char *buf, size_t n)
{
    buf[0] = 0;
#ifdef _WIN32
    HMODULE m = NULL;
    if (!GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                            (LPCSTR)(void *)own_dir, &m))
        return;
    DWORD len = GetModuleFileNameA(m, buf, (DWORD)n);
    if (len == 0 || len >= n) { buf[0] = 0; return; }
    char *sl = strrchr(buf, '\\');
    if (sl) sl[1] = 0; else buf[0] = 0;
#else
    Dl_info di;
    if (!dladdr((void *)own_dir, &di) || !di.dli_fname || strlen(di.dli_fname) >= n) return;
    strcpy(buf, di.dli_fname);
    char *sl = strrchr(buf, '/');
    if (sl) sl[1] = 0; else buf[0] = 0;
#endif
}

int m17_voice_load(const char *path)
{
    if (c2.h) return 0;
#ifdef _WIN32
    static const char *names[] = { "libcodec2.dll", "codec2.dll" };
#elif defined(__APPLE__)
    static const char *names[] = { "libcodec2.dylib", "libcodec2.1.2.dylib" };
#else
    static const char *names[] = { "libcodec2.so.1.2", "libcodec2.so" };
#endif
    enum { NN = sizeof names / sizeof names[0] };
    static char beside[NN][1024];
    char dir[960];
    own_dir(dir, sizeof dir);
    for (size_t i = 0; i < NN; i++)
        snprintf(beside[i], sizeof beside[i], "%s%s", dir, dir[0] ? names[i] : "");
    const char *cands[2 + 2 * NN + 1];
    size_t nc = 0;
    cands[nc++] = path;
    cands[nc++] = getenv("M17LINK_CODEC2");
    for (size_t i = 0; i < NN; i++) cands[nc++] = beside[i];      /* next to this module */
    for (size_t i = 0; i < NN; i++) cands[nc++] = names[i];       /* the system's search order */
#if !defined(_WIN32) && !defined(__APPLE__)
    cands[nc++] = "build/codec2/install/lib/libcodec2.so";        /* tools/scripts/build_codec2.sh, from the repo */
#endif
    const char *bad = NULL;
    for (size_t i = 0; i < nc; i++) {
        if (!cands[i] || !*cands[i]) continue;
        void *h = DLOPEN(cands[i]);
        if (!h) continue;
        c2.create = (struct CODEC2 * (*)(int)) DLSYM(h, "codec2_create");
        c2.destroy = (void (*)(struct CODEC2 *))DLSYM(h, "codec2_destroy");
        c2.encode = (void (*)(struct CODEC2 *, unsigned char *, short *))DLSYM(h, "codec2_encode");
        c2.decode = (void (*)(struct CODEC2 *, short *, const unsigned char *))DLSYM(h, "codec2_decode");
        c2.spf = (int (*)(struct CODEC2 *))DLSYM(h, "codec2_samples_per_frame");
        c2.bpf = (int (*)(struct CODEC2 *))DLSYM(h, "codec2_bytes_per_frame");
        if (c2.create && c2.destroy && c2.encode && c2.decode && c2.spf && c2.bpf) { c2.h = h; return 0; }
        bad = cands[i];          /* not Codec 2, or a damaged build: keep looking */
    }
    if (bad) {
        c2.err = "a library named like Codec 2 was found but lacks the codec2_* functions (wrong or damaged file)";
        return -1;
    }
#ifdef _WIN32
    c2.err = "libcodec2.dll not found: it ships next to m17link.dll in the Windows package; or set M17LINK_CODEC2 to its full path";
#else
    c2.err = "libcodec2 not found: install your distribution's codec2 package, run tools/scripts/build_codec2.sh, or set M17LINK_CODEC2";
#endif
    return -1;
}

bool m17_voice_available(void) { return c2.h != NULL; }
const char *m17_voice_error(void) { return c2.err ? c2.err : ""; }

m17_voice_t *m17_voice_new(int bitrate)
{
    if (!c2.h && m17_voice_load(NULL) != 0) return NULL;
    int mode = bitrate == 3200 ? 0 : bitrate == 1600 ? 2 : -1;
    if (mode < 0) return NULL;
    m17_voice_t *v = calloc(1, sizeof *v);
    if (!v) return NULL;
    v->st = c2.create(mode);
    if (!v->st) { free(v); return NULL; }
    v->bitrate = bitrate;
    v->spf = c2.spf(v->st);
    if (c2.bpf(v->st) != 8 || (bitrate == 3200 && v->spf != 160) || (bitrate == 1600 && v->spf != 320)) {
        c2.destroy(v->st); free(v); return NULL;
    }
    return v;
}

void m17_voice_free(m17_voice_t *v) { if (v) { c2.destroy(v->st); free(v); } }

int m17_voice_decode(m17_voice_t *v, const uint8_t payload[16], int16_t pcm[M17_VOICE_SAMPLES])
{
    if (!v) return -1;
    if (v->bitrate == 3200) {
        c2.decode(v->st, pcm, payload);
        c2.decode(v->st, pcm + 160, payload + 8);
    } else c2.decode(v->st, pcm, payload);
    memcpy(v->last, payload, 16);
    v->have_last = 1;
    v->run = 0;
    return M17_VOICE_SAMPLES;
}

/* The radio's rule for a lost frame (c2fx, which the DM32 firmware runs): the last frame again, 3.125 dB quieter each
 * 20 ms, for up to 80 ms (four 3200 frames, two stream frames), then silence. */
#define CONCEAL_STREAM_FRAMES 2

int m17_voice_conceal(m17_voice_t *v, int16_t pcm[M17_VOICE_SAMPLES])
{
    if (!v) return -1;
    memset(pcm, 0, M17_VOICE_SAMPLES * sizeof pcm[0]);
    if (!v->have_last || v->run >= CONCEAL_STREAM_FRAMES) return M17_VOICE_SAMPLES;
    int run = v->run;
    m17_voice_decode(v, v->last, pcm);   /* resets run and keeps last: restore the run below */
    v->run = run + 1;
    double g = 1.0;
    for (int i = 0; i < M17_VOICE_SAMPLES; i++) {
        if (i % 160 == 0) g = pow(10.0, -3.125 * (2 * run + 1 + i / 160) / 20.0);
        pcm[i] = (int16_t)(pcm[i] * g);
    }
    return M17_VOICE_SAMPLES;
}

void m17_voice_reset(m17_voice_t *v)
{
    if (v) { v->have_last = 0; v->run = 0; }
}

int m17_voice_encode(m17_voice_t *v, const int16_t pcm[M17_VOICE_SAMPLES], const uint8_t *data8, uint8_t payload[16])
{
    if (!v) return -1;
    short tmp[M17_VOICE_SAMPLES];
    memcpy(tmp, pcm, sizeof tmp);
    if (v->bitrate == 3200) {
        c2.encode(v->st, payload, tmp);
        c2.encode(v->st, payload + 8, tmp + 160);
    } else {
        c2.encode(v->st, payload, tmp);
        if (data8) memcpy(payload + 8, data8, 8); else memset(payload + 8, 0, 8);
    }
    return 16;
}
