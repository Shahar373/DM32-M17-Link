/* SPDX-License-Identifier: MIT */
/* Log-structured store with wear levelling, power-cut recovery and schema migration (m17l_log.h) */
#include "m17l_log.h"

#include <string.h>

#define SEC_MAGIC 0x4D313747u   /* "M17G" */
#define REC_MAGIC 0x4D313752u   /* "M17R" */
#define CHUNK 32u               /* read buffer on the stack: the UI task is small */

static void put32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v; }
static uint32_t get32(const uint8_t *p) { return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3]; }
static size_t pad4(size_t n) { return (n + 3u) & ~(size_t)3u; }
static bool newer(uint32_t a, uint32_t b) { return (int32_t)(a - b) > 0; }

/* CRC-32 (IEEE, reflected), incremental: crc_add(crc_add(0xFFFFFFFF, a), b) ^ 0xFFFFFFFF */
static uint32_t crc_add(uint32_t c, const uint8_t *p, size_t n)
{
    while (n--) {
        c ^= *p++;
        for (unsigned k = 0; k < 8; k++)
            c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
    }
    return c;
}

static bool all_ff(const uint8_t *p, size_t n)
{
    while (n--)
        if (*p++ != 0xFF)
            return false;
    return true;
}

/* CRC of a record: header bytes 4..11 (sequence, schema and length) and the payload as stored */
static bool rec_crc(const m17l_flash_ops_t *f, unsigned s, size_t off, const uint8_t *h, size_t len, uint32_t *out)
{
    uint8_t b[CHUNK];
    uint32_t c = crc_add(0xFFFFFFFFu, h + 4, 8);
    for (size_t at = 0; at < len;) {
        size_t n = len - at < CHUNK ? len - at : CHUNK;
        if (!f->read(f->ctx, s, off + M17L_LOG_REC_HDR + at, b, n))
            return false;
        c = crc_add(c, b, n);
        at += n;
    }
    *out = c ^ 0xFFFFFFFFu;
    return true;
}

/* The whole sector reads 0xFF (skip bytes before `from`) */
static bool sector_blank(const m17l_flash_ops_t *f, unsigned s, size_t from)
{
    uint8_t b[CHUNK];
    for (size_t at = from; at < f->sector_size;) {
        size_t n = f->sector_size - at < CHUNK ? f->sector_size - at : CHUNK;
        if (!f->read(f->ctx, s, at, b, n) || !all_ff(b, n))
            return false;
        at += n;
    }
    return true;
}

/* Blank, or only a sector header of ours cut short on a blank sector */
static bool blank_or_torn_header(const m17l_flash_ops_t *f, unsigned s)
{
    uint8_t h[4], m[4];
    if (!f->read(f->ctx, s, 0, h, sizeof h))
        return false;
    put32(m, SEC_MAGIC);
    for (unsigned i = 0; i < 4; i++)
        if ((h[i] & m[i]) != m[i])
            return false;   /* a bit cleared that our magic keeps: programming only clears bits */
    return sector_blank(f, s, M17L_LOG_SEC_HDR);
}

static void scan_sector(m17l_log_t *l, unsigned s, size_t *free_at)
{
    const m17l_flash_ops_t *f = l->f;
    uint8_t h[M17L_LOG_REC_HDR];
    size_t S = f->sector_size;

    *free_at = 0;
    l->gen[s] = 0;
    l->erases[s] = 0;
    if (!f->read(f->ctx, s, 0, h, M17L_LOG_SEC_HDR) || get32(h) != SEC_MAGIC ||
        (crc_add(0xFFFFFFFFu, h, 12) ^ 0xFFFFFFFFu) != get32(h + 12) || get32(h + 4) == 0 ||
        get32(h + 4) == 0xFFFFFFFFu)
        return;             /* blank, torn erase, torn header or someone else's: not a sector of ours */
    l->gen[s] = get32(h + 4);
    l->erases[s] = get32(h + 8);

    for (size_t off = M17L_LOG_SEC_HDR; off + M17L_LOG_REC_OVERHEAD <= S;) {
        if (!f->read(f->ctx, s, off, h, sizeof h))
            return;
        if (all_ff(h, sizeof h)) {
            *free_at = off;             /* the first free place: appends go here */
            return;
        }
        uint32_t seq = get32(h + 4), sl = get32(h + 8), crc;
        size_t len = sl & 0xFFFFu;
        uint8_t cw[4];
        if (get32(h) != REC_MAGIC || len == 0 || off + M17L_LOG_REC_OVERHEAD + pad4(len) > S ||
            !f->read(f->ctx, s, off + M17L_LOG_REC_HDR + pad4(len), cw, 4) || get32(cw) != 0 ||
            !rec_crc(f, s, off, h, len, &crc) || crc != get32(h + 12)) {
            l->torn_seen++;             /* a cut while it was written: this sector takes no more records */
            return;
        }
        if (l->newest_seq == 0 || newer(seq, l->newest_seq)) {
            l->newest_seq = seq;
            l->newest_sec = s;
            l->newest_off = off;
            l->newest_schema = (uint16_t)(sl >> 16);
            l->newest_len = (uint16_t)len;
        }
        off += M17L_LOG_REC_OVERHEAD + pad4(len);
    }
    /* full */
}

bool m17l_log_open(m17l_log_t *l, const m17l_flash_ops_t *f, unsigned nsec, uint16_t schema)
{
    memset(l, 0, sizeof *l);
    if (f == NULL || nsec < 2 || nsec > M17L_LOG_MAX_SECTORS || f->sector_size < 64 || (f->sector_size & 3u) != 0)
        return false;
    l->f = f;
    l->nsec = nsec;
    l->schema = schema;
    bool have_head = false;
    for (unsigned s = 0; s < nsec; s++) {
        size_t fr;
        scan_sector(l, s, &fr);
        if (l->gen[s] != 0 && (!have_head || newer(l->gen[s], l->gen[l->head]))) {
            have_head = true;
            l->head = s;
            l->head_free = fr;
        }
    }
    if (!have_head) {
        l->head_free = 0;
        for (unsigned s = 0; s < nsec; s++)
            if (!blank_or_torn_header(f, s))
                l->foreign = true;
    }
    return true;
}

bool m17l_log_claim(m17l_log_t *l)
{
    if (!l->foreign)
        return false;
    l->claimed = true;
    return true;
}

m17l_log_result_t m17l_log_load(m17l_log_t *l, uint8_t *img, size_t cap, size_t *len, uint16_t *schema)
{
    if (l->f == NULL)
        return M17L_LOG_BAD_AREA;
    if (l->newest_seq == 0)
        return M17L_LOG_EMPTY;
    if (l->newest_len > cap)
        return M17L_LOG_TOO_BIG;
    if (!l->f->read(l->f->ctx, l->newest_sec, l->newest_off + M17L_LOG_REC_HDR, img, l->newest_len))
        return M17L_LOG_FLASH;
    *len = l->newest_len;
    if (schema != NULL)
        *schema = l->newest_schema;
    return l->newest_schema > l->schema ? M17L_LOG_NEWER : M17L_LOG_OK;
}

static bool same_as_newest(const m17l_log_t *l, const uint8_t *img, size_t len)
{
    uint8_t b[CHUNK];
    if (l->newest_seq == 0 || l->newest_schema != l->schema || l->newest_len != len)
        return false;
    for (size_t at = 0; at < len;) {
        size_t n = len - at < CHUNK ? len - at : CHUNK;
        if (!l->f->read(l->f->ctx, l->newest_sec, l->newest_off + M17L_LOG_REC_HDR + at, b, n) ||
            memcmp(b, img + at, n) != 0)
            return false;
        at += n;
    }
    return true;
}

/* Erase the sector that is next in the ring and make it the head */
static bool new_head(m17l_log_t *l)
{
    const m17l_flash_ops_t *f = l->f;
    unsigned v = l->nsec;
    uint32_t maxgen = 0, maxerase = 0;
    for (unsigned s = 0; s < l->nsec; s++) {
        if (l->gen[s] != 0 && (maxgen == 0 || newer(l->gen[s], maxgen)))
            maxgen = l->gen[s];
        if (l->gen[s] != 0 && l->erases[s] > maxerase)
            maxerase = l->erases[s];
    }
    /* never the sector with the newest record; a sector that is not ours (blank or torn) first, then the oldest */
    for (unsigned s = 0; s < l->nsec; s++) {
        if (l->newest_seq != 0 && s == l->newest_sec)
            continue;
        if (v == l->nsec || (l->gen[v] != 0 && (l->gen[s] == 0 || newer(l->gen[v], l->gen[s]))))
            v = s;
    }
    if (v == l->nsec)
        return false;
    /* a blank sector needs no erase */
    bool blank = l->gen[v] == 0 && sector_blank(f, v, 0);
    uint32_t count = (l->gen[v] != 0 ? l->erases[v] : maxerase) + (blank ? 0u : 1u);
    uint32_t gen = maxgen + 1u;
    if (gen == 0 || gen == 0xFFFFFFFFu)
        gen = 1;
    l->gen[v] = 0;              /* until the header is whole */
    l->head_free = 0;
    uint8_t h[M17L_LOG_SEC_HDR];
    put32(h, SEC_MAGIC);
    put32(h + 4, gen);
    put32(h + 8, count);
    put32(h + 12, crc_add(0xFFFFFFFFu, h, 12) ^ 0xFFFFFFFFu);
    if (!blank) {
        l->erases_done++;
        if (!f->erase(f->ctx, v))
            return false;
    }
    if (!f->program(f->ctx, v, 0, h, sizeof h))
        return false;
    l->gen[v] = gen;
    l->erases[v] = count;
    l->head = v;
    l->head_free = M17L_LOG_SEC_HDR;
    return true;
}

m17l_log_result_t m17l_log_save(m17l_log_t *l, const uint8_t *img, size_t len)
{
    const m17l_flash_ops_t *f = l->f;
    if (f == NULL)
        return M17L_LOG_BAD_AREA;
    if (l->newest_seq != 0 && l->newest_schema > l->schema)
        return M17L_LOG_NEWER;
    if (l->foreign && !l->claimed)
        return M17L_LOG_FOREIGN;
    if (img == NULL || len == 0 || len > 0xFFFFu || M17L_LOG_SEC_HDR + M17L_LOG_REC_OVERHEAD + pad4(len) >
        f->sector_size)
        return M17L_LOG_TOO_BIG;
    if (same_as_newest(l, img, len)) {
        l->skipped++;
        return M17L_LOG_OK;
    }
    size_t need = M17L_LOG_REC_OVERHEAD + pad4(len);
    if (l->head_free == 0 || l->gen[l->head] == 0 || l->head_free + need > f->sector_size) {
        if (!new_head(l))
            return M17L_LOG_FLASH;
    }
    unsigned s = l->head;
    size_t off = l->head_free;
    uint32_t seq = l->newest_seq + 1u;
    if (seq == 0)
        seq = 1;
    uint8_t h[M17L_LOG_REC_HDR], zero[4] = { 0, 0, 0, 0 };
    put32(h, REC_MAGIC);
    put32(h + 4, seq);
    put32(h + 8, ((uint32_t)l->schema << 16) | (uint32_t)len);
    put32(h + 12, crc_add(crc_add(0xFFFFFFFFu, h + 4, 8), img, len) ^ 0xFFFFFFFFu);
    /* header, payload, then the commit word: the record counts only once the last write is whole */
    l->head_free = 0;           /* if anything fails, this sector takes no more */
    if (!f->program(f->ctx, s, off, h, sizeof h) || !f->program(f->ctx, s, off + M17L_LOG_REC_HDR, img, len) ||
        !f->program(f->ctx, s, off + M17L_LOG_REC_HDR + pad4(len), zero, 4))
        return M17L_LOG_FLASH;
    l->head_free = off + need;
    l->newest_seq = seq;
    l->newest_sec = s;
    l->newest_off = off;
    l->newest_schema = l->schema;
    l->newest_len = (uint16_t)len;
    l->saves++;
    return M17L_LOG_OK;
}

void m17l_log_wear(const m17l_log_t *l, uint32_t *min, uint32_t *max)
{
    bool any = false;
    *min = *max = 0;
    for (unsigned s = 0; s < l->nsec; s++) {
        if (l->gen[s] == 0)
            continue;
        if (!any || l->erases[s] < *min)
            *min = l->erases[s];
        if (!any || l->erases[s] > *max)
            *max = l->erases[s];
        any = true;
    }
}

m17l_log_result_t m17l_log_migrate(const m17l_log_step_t *steps, unsigned nsteps, uint16_t schema, uint16_t target,
                                   uint8_t *buf, size_t *len, size_t cap)
{
    if (schema > target)
        return M17L_LOG_NEWER;
    for (unsigned k = schema; k < target; k++) {
        if (k >= nsteps || steps[k] == NULL)
            return M17L_LOG_MIGRATE;
        size_t n = steps[k](buf, *len, cap);
        if (n == 0 || n > cap)
            return M17L_LOG_MIGRATE;
        *len = n;
    }
    return M17L_LOG_OK;
}

const char *m17l_area_check(uint32_t addr, uint32_t size, uint32_t erase, uint32_t floor, const m17l_range_t *keep,
                            unsigned nkeep)
{
    if (size == 0)
        return "no area allocated";
    if (erase == 0 || addr % erase != 0 || size % erase != 0)
        return "not aligned to the erase unit";
    if (size / erase < 2 || size / erase > M17L_LOG_MAX_SECTORS)
        return "needs 2 to 16 erase units";
    if (addr + size < addr)
        return "wraps past the end of the address space";
    if (addr < floor)
        return "below the write floor";
    for (unsigned i = 0; i < nkeep; i++)
        if (keep[i].size != 0 && addr < keep[i].addr + keep[i].size && keep[i].addr < addr + size)
            return keep[i].what != NULL ? keep[i].what : "overlaps a protected range";
    return NULL;
}
