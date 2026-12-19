/* SPDX-License-Identifier: MIT */
#include "rfkv_sim.h"

#include <string.h>

#define HDR 12u
#define MAGIC 0x564B4652u     /* simulation magic "RFKV" little endian, not the real one */
#define VERSION 1u
#define J_MAGIC 0x4A4E4C31u
#define ENTRY_HDR 4u

static uint32_t crc32(uint32_t c, const uint8_t *p, size_t n)
{
    c = ~c;
    while (n--) {
        c ^= *p++;
        for (int i = 0; i < 8; i++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
    }
    return ~c;
}
static uint16_t g16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static uint32_t g32(const uint8_t *p) { return (uint32_t)g16(p) | ((uint32_t)g16(p + 2) << 16); }
static void p16(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static void p32(uint8_t *p, uint32_t v) { p16(p, v); p16(p + 2, v >> 16); }

static uint32_t rnd(rfkv_sim_t *f) { f->seed = f->seed * 1664525u + 1013904223u; return f->seed >> 8; }

/* ---- simulated NOR primitives with power-cut injection ---- */
static bool step(rfkv_sim_t *f)               /* true: the operation completes; false: the power fails inside it */
{
    if (f->cut) return false;
    f->ops++;
    if (f->cut_at >= 0 && f->ops >= f->cut_at) { f->cut = true; return false; }
    return true;
}

static bool sim_erase(rfkv_sim_t *f, uint8_t *sector)
{
    f->erases++;
    if (!step(f)) {                           /* worst case: a half-erased sector reads as noise */
        for (size_t i = 0; i < RFKV_SECTOR; i++) sector[i] = (uint8_t)(rnd(f) & 0xFFu);
        return false;
    }
    memset(sector, 0xFF, RFKV_SECTOR);
    return true;
}

static bool sim_program(rfkv_sim_t *f, uint8_t *sector, size_t off, const uint8_t *src, size_t len)
{
    for (size_t at = 0; at < len;) {          /* 256-byte pages */
        size_t n = 256u - ((off + at) & 255u);
        if (n > len - at) n = len - at;
        f->pages++;
        if (!step(f)) {                       /* a cut page: the first part is programmed, the rest is not */
            size_t k = (size_t)(rnd(f) % (n + 1u));
            for (size_t i = 0; i < k; i++) sector[off + at + i] &= src[at + i];
            return false;
        }
        for (size_t i = 0; i < n; i++) sector[off + at + i] &= src[at + i];     /* NOR: only 1 -> 0 */
        at += n;
    }
    return true;
}

/* ---- the area ---- */
typedef enum { A_EMPTY, A_VALID, A_BAD, A_NEWER } astate_t;

static astate_t check(const rfkv_sim_t *f, const uint8_t *s, uint16_t *len)
{
    if (f->newer_version) return A_NEWER;
    if (g32(s) != MAGIC) {
        for (unsigned i = 0; i < HDR; i++) if (s[i] != 0xFF) return A_BAD;
        return A_EMPTY;
    }
    if (s[4] != VERSION) return s[4] > VERSION ? A_NEWER : A_BAD;
    uint16_t hdr = s[5], n = g16(s + 6);
    if (hdr < HDR || (uint32_t)hdr + n > RFKV_SECTOR) return A_BAD;
    if (crc32(0, s + hdr, n) != g32(s + 8)) return A_BAD;
    for (uint32_t at = 0; at < n;) {
        if (n - at < ENTRY_HDR || g16(s + hdr + at + 2) > n - at - ENTRY_HDR) return A_BAD;
        at += ENTRY_HDR + g16(s + hdr + at + 2);
    }
    *len = n;
    return A_VALID;
}

bool rfkv_sim_valid(const rfkv_sim_t *f) { uint16_t n; return check(f, f->main, &n) == A_VALID; }

void rfkv_sim_init(rfkv_sim_t *f)
{
    uint32_t seed = f->seed ? f->seed : 1u;
    memset(f, 0, sizeof *f);
    memset(f->main, 0xFF, RFKV_SECTOR);
    memset(f->jhdr, 0xFF, RFKV_SECTOR);
    memset(f->j1, 0xFF, RFKV_SECTOR);
    f->cut_at = -1;
    f->seed = seed;
}

/* the whole new sector image from the old one with one key set (NULL value: removed) */
static bool build(const rfkv_sim_t *f, uint16_t key, const uint8_t *val, size_t len, uint8_t *out)
{
    uint16_t n = 0;
    astate_t st = check(f, f->main, &n);
    const uint8_t *old = f->main + (st == A_VALID ? f->main[5] : 0);
    uint32_t at = HDR, replaced = 0;
    memset(out, 0xFF, RFKV_SECTOR);
    if (st == A_VALID) {
        for (uint32_t i = 0; i < n;) {
            uint16_t k = g16(old + i), l = g16(old + i + 2);
            if (k == key) {
                replaced = 1;
                if (val != NULL) {
                    if (at + ENTRY_HDR + len > RFKV_SECTOR) return false;
                    p16(out + at, key); p16(out + at + 2, (uint32_t)len); memcpy(out + at + ENTRY_HDR, val, len);
                    at += ENTRY_HDR + (uint32_t)len;
                }
            } else {                               /* every other owner's entry is kept byte for byte, in place */
                if (at + ENTRY_HDR + l > RFKV_SECTOR) return false;
                memcpy(out + at, old + i, ENTRY_HDR + l);
                at += ENTRY_HDR + l;
            }
            i += ENTRY_HDR + l;
        }
    }
    if (!replaced && val != NULL) {
        if (at + ENTRY_HDR + len > RFKV_SECTOR) return false;
        p16(out + at, key); p16(out + at + 2, (uint32_t)len); memcpy(out + at + ENTRY_HDR, val, len);
        at += ENTRY_HDR + (uint32_t)len;
    }
    p32(out, MAGIC);
    out[4] = VERSION; out[5] = HDR;
    p16(out + 6, at - HDR);
    p32(out + 8, crc32(0, out + HDR, at - HDR));
    return true;
}

/* storage_sector_write(): the journaled rewrite. Returns 0 ok, nonzero when the power failed or the data did not fit */
static int sector_write(rfkv_sim_t *f, const uint8_t *data)
{
    uint8_t h[16];
    uint8_t done = 0;
    uint32_t crc = crc32(0, data, RFKV_SECTOR);
    if (memcmp(f->main, data, RFKV_SECTOR) == 0) return 0;         /* same(): an unchanged sector is not written */
    p32(h, J_MAGIC); p32(h + 4, 0); p32(h + 8, crc); p32(h + 12, crc32(0, h, 12));
    if (!sim_erase(f, f->j1) || !sim_program(f, f->j1, 0, data, RFKV_SECTOR)) return 1;
    if (crc32(0, f->j1, RFKV_SECTOR) != crc) return 1;
    if (!sim_erase(f, f->jhdr) || !sim_program(f, f->jhdr, 0, h, sizeof h)) return 1;
    if (!sim_erase(f, f->main) || !sim_program(f, f->main, 0, data, RFKV_SECTOR)) return 1;
    if (memcmp(f->main, data, RFKV_SECTOR) != 0) return 1;
    if (!sim_program(f, f->jhdr, 16, &done, 1)) return 1;        /* the done flag (J_DONE) */
    return 0;
}

/* storage's replay(): a journal header that is valid and not done, with a J1 that matches its CRC, is copied over */
void rfkv_sim_power_on(rfkv_sim_t *f)
{
    f->cut = false;
    f->cut_at = -1;
    const uint8_t *h = f->jhdr;
    if (g32(h) == J_MAGIC && crc32(0, h, 12) == g32(h + 12) && h[16] == 0xFF && crc32(0, f->j1, RFKV_SECTOR) == g32(h + 8)) {
        uint8_t done = 0;
        sim_erase(f, f->main);
        sim_program(f, f->main, 0, f->j1, RFKV_SECTOR);
        sim_program(f, f->jhdr, 16, &done, 1);
    }
}

static int kv_write(rfkv_sim_t *f, uint16_t key, const uint8_t *val, size_t len)
{
    static uint8_t img[RFKV_SECTOR];
    uint16_t n;
    astate_t st = check(f, f->main, &n);
    if (st == A_NEWER || st == A_BAD) return M17SET_KV_UNUSABLE;     /* a foreign or damaged area is never written */
    if (!build(f, key, val, len, img)) return M17SET_KV_IOERR;
    f->erases = f->pages = 0;
    int r = sector_write(f, img);
    f->busy_ms_max = f->erases * RFKV_ERASE_MS_MAX + f->pages * RFKV_PAGE_MS_MAX;
    return r ? M17SET_KV_IOERR : M17SET_KV_OK;
}

int rfkv_sim_put(rfkv_sim_t *f, uint16_t key, const uint8_t *val, size_t len) { return kv_write(f, key, val, len); }

int rfkv_sim_get(rfkv_sim_t *f, uint16_t key, uint8_t *buf, size_t cap, size_t *len)
{
    uint16_t n;
    astate_t st = check(f, f->main, &n);
    if (st == A_NEWER || st == A_BAD) return M17SET_KV_UNUSABLE;
    if (st == A_EMPTY) return M17SET_KV_ABSENT;
    const uint8_t *d = f->main + f->main[5];
    for (uint32_t i = 0; i < n;) {
        uint16_t k = g16(d + i), l = g16(d + i + 2);
        if (k == key) {
            if (l > cap) return M17SET_KV_IOERR;
            memcpy(buf, d + i + ENTRY_HDR, l);
            *len = l;
            return M17SET_KV_OK;
        }
        i += ENTRY_HDR + l;
    }
    return M17SET_KV_ABSENT;
}

size_t rfkv_sim_count(rfkv_sim_t *f)
{
    uint16_t n;
    if (check(f, f->main, &n) != A_VALID) return (size_t)-1;
    size_t c = 0;
    for (uint32_t i = 0; i < n; c++) i += ENTRY_HDR + g16(f->main + f->main[5] + i + 2);
    return c;
}

static int kv_get_cb(void *c, uint16_t key, uint8_t *buf, size_t cap, size_t *len) { return rfkv_sim_get((rfkv_sim_t *)c, key, buf, cap, len); }
static int kv_set_cb(void *c, uint16_t key, const uint8_t *v, size_t len) { return kv_write((rfkv_sim_t *)c, key, v, len); }

m17set_kv_t rfkv_sim_kv(rfkv_sim_t *f)
{
    m17set_kv_t kv = { kv_get_cb, kv_set_cb, f };
    return kv;
}
