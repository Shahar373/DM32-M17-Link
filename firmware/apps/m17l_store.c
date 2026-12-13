/* SPDX-License-Identifier: MIT */
/* A/B record store and RAM flash model (m17l_store.h) */
#include "m17l_store.h"

#include <string.h>

#include "m17l_log.h"   /* m17l_simflash_init_n */
#include "m17l_msgr.h"  /* m17l_crc32 */

#define REC_MAGIC 0x4D313753u   /* "M17S" */

static void put32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v; }
static uint32_t get32(const uint8_t *p) { return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3]; }

/* A sector's header if it is intact: seq, len; the payload's CRC is checked by the caller */
static bool header(const m17l_flash_ops_t *f, unsigned s, uint32_t *seq, uint32_t *len, uint32_t *crc)
{
    uint8_t h[M17L_STORE_HDR];
    if (!f->read(f->ctx, s, 0, h, sizeof h) || get32(h) != REC_MAGIC)
        return false;
    *seq = get32(h + 4);
    *len = get32(h + 8);
    *crc = get32(h + 12);
    return *len > 0 && *len <= f->sector_size - M17L_STORE_HDR && *seq != 0xFFFFFFFFu;
}

static bool payload_ok(const m17l_flash_ops_t *f, unsigned s, uint32_t len, uint32_t crc, uint8_t *buf, size_t cap)
{
    if (len > cap || !f->read(f->ctx, s, M17L_STORE_HDR, buf, len))
        return false;
    return m17l_crc32(buf, len) == crc;
}

size_t m17l_store_load(const m17l_flash_ops_t *f, uint8_t *img, size_t cap)
{
    uint32_t seq[2] = { 0, 0 }, len[2], crc[2];
    bool ok[2];
    for (unsigned s = 0; s < 2; s++)
        ok[s] = header(f, s, &seq[s], &len[s], &crc[s]);
    /* newest first; fall back to the other when its payload is damaged (a cut while the new copy was written) */
    unsigned first = (ok[0] && ok[1]) ? ((int32_t)(seq[1] - seq[0]) > 0 ? 1u : 0u) : (ok[1] ? 1u : 0u);
    for (unsigned k = 0; k < 2; k++) {
        unsigned s = k == 0 ? first : 1u - first;
        if (ok[s] && payload_ok(f, s, len[s], crc[s], img, cap))
            return len[s];
    }
    return 0;
}

bool m17l_store_save(const m17l_flash_ops_t *f, const uint8_t *img, size_t len)
{
    uint32_t seq[2] = { 0, 0 }, l, c;
    bool ok[2];
    if (img == NULL || len == 0 || len > f->sector_size - M17L_STORE_HDR)
        return false;
    for (unsigned s = 0; s < 2; s++)
        ok[s] = header(f, s, &seq[s], &l, &c);
    unsigned target;
    uint32_t next;
    if (ok[0] && ok[1]) {
        bool one_newer = (int32_t)(seq[1] - seq[0]) > 0;
        target = one_newer ? 0u : 1u;
        next = (one_newer ? seq[1] : seq[0]) + 1u;
    } else if (ok[0] || ok[1]) {
        target = ok[0] ? 1u : 0u;
        next = (ok[0] ? seq[0] : seq[1]) + 1u;
    } else {
        target = 0;
        next = 1;
    }
    if (next == 0xFFFFFFFFu)
        next = 1;
    uint8_t h[M17L_STORE_HDR];
    put32(h, REC_MAGIC);
    put32(h + 4, next);
    put32(h + 8, (uint32_t)len);
    put32(h + 12, m17l_crc32(img, len));
    /* erase, payload, then the header: until the header is whole the sector does not count */
    return f->erase(f->ctx, target) && f->program(f->ctx, target, M17L_STORE_HDR, img, len) &&
           f->program(f->ctx, target, 0, h, sizeof h);
}

/* ---- RAM flash model --------------------------------------------------------------------------------------------- */
static bool sim_erase(void *ctx, unsigned sector)
{
    m17l_simflash_t *s = ctx;
    if (s->dead || sector >= s->nsec)
        return false;
    uint8_t *p = s->mem + sector * s->sector_size;
    if (s->cut_after == 0) {            /* the power goes during the erase: half of it done */
        memset(p, 0xFF, s->sector_size / 2);
        s->dead = true;
        return false;
    }
    if (s->cut_after > 0)
        s->cut_after--;
    memset(p, 0xFF, s->sector_size);
    s->erases++;
    if (sector < 16)
        s->sec_erases[sector]++;
    return true;
}

static bool sim_program(void *ctx, unsigned sector, size_t off, const uint8_t *data, size_t len)
{
    m17l_simflash_t *s = ctx;
    if (s->dead || sector >= s->nsec || off + len > s->sector_size)
        return false;
    uint8_t *p = s->mem + sector * s->sector_size + off;
    for (size_t i = 0; i < len; i++) {
        if (s->cut_after == 0) {
            s->dead = true;
            return false;
        }
        if (s->cut_after > 0)
            s->cut_after--;
        p[i] &= data[i];        /* NOR: programming only clears bits */
    }
    s->programs++;
    return true;
}

static bool sim_read(void *ctx, unsigned sector, size_t off, uint8_t *data, size_t len)
{
    m17l_simflash_t *s = ctx;
    if (sector >= s->nsec || off + len > s->sector_size)
        return false;
    memcpy(data, s->mem + sector * s->sector_size + off, len);
    return true;
}

void m17l_simflash_init_n(m17l_simflash_t *s, uint8_t *mem, size_t sector_size, unsigned nsec)
{
    memset(s, 0, sizeof *s);
    s->mem = mem;
    s->sector_size = sector_size;
    s->nsec = nsec;
    s->cut_after = -1;
    memset(mem, 0xFF, nsec * sector_size);
}

void m17l_simflash_init(m17l_simflash_t *s, uint8_t *mem, size_t sector_size)
{
    m17l_simflash_init_n(s, mem, sector_size, 2);
}

uint32_t m17l_simflash_erases(const m17l_simflash_t *s, unsigned sector)
{
    return sector < 16 ? s->sec_erases[sector] : 0;
}

m17l_flash_ops_t m17l_simflash_ops(m17l_simflash_t *s)
{
    m17l_flash_ops_t f = { sim_erase, sim_program, sim_read, s->sector_size, s };
    return f;
}
