/* SPDX-License-Identifier: MIT */
/* m17s: portable record store (research, Phase 18A). See m17s.h and docs/phase18a/STORAGE_ARCHITECTURE.md. */
#include "m17s.h"

#include <string.h>

enum { S_NONE, S_FREE, S_USED, S_HEAD, S_DIRTY, S_BLANK, S_BAD };
enum { R_LIVE = 1, R_OBSOLETE, R_UNCOMMITTED, R_BADCRC };

#define CHUNK 64u
#define NOHEAD 0xFFFFu

typedef struct {
    uint8_t type, ver, flags;
    uint16_t len;
    uint32_t id, seq, pcrc;
} rhdr_t;

/* ---- CRC-32 (IEEE 802.3, reflected), nibble table: 64 bytes of read-only data ---- */
static const uint32_t crc_nib[16] = {
    0x00000000u, 0x1DB71064u, 0x3B6E20C8u, 0x26D930ACu, 0x76DC4190u, 0x6B6B51F4u, 0x4DB26158u, 0x5005713Cu,
    0xEDB88320u, 0xF00F9344u, 0xD6D6A3E8u, 0xCB61B38Cu, 0x9B64C2B0u, 0x86D3D2D4u, 0xA00AE278u, 0xBDBDF21Cu,
};

uint32_t m17s_crc32(uint32_t crc, const void *data, size_t len)
{
    const uint8_t *p = (const uint8_t *)data;
    crc = ~crc;
    while (len--) {
        crc ^= *p++;
        crc = (crc >> 4) ^ crc_nib[crc & 15u];
        crc = (crc >> 4) ^ crc_nib[crc & 15u];
    }
    return ~crc;
}

const char *m17s_strerror(int e)
{
    switch (e) {
    case M17S_OK: return "ok";
    case M17S_ERR_IO: return "device error";
    case M17S_ERR_CORRUPT: return "corrupt record";
    case M17S_ERR_NOENT: return "not found";
    case M17S_ERR_FULL: return "storage full";
    case M17S_ERR_QUOTA: return "category quota exceeded";
    case M17S_ERR_INVAL: return "invalid argument";
    case M17S_ERR_TOOBIG: return "too big";
    case M17S_ERR_FOREIGN: return "foreign data in the area";
    case M17S_ERR_NEWER: return "newer format";
    case M17S_ERR_RDONLY: return "read only";
    case M17S_ERR_BUSY: return "blob open";
    case M17S_ERR_EXIST: return "exists";
    default: return "?";
    }
}

/* ---- little-endian helpers ---- */
static void put16(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static void put32(uint8_t *p, uint32_t v) { put16(p, v); put16(p + 2, v >> 16); }
static uint32_t get16(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1] << 8; }
static uint32_t get32(const uint8_t *p) { return get16(p) | get16(p + 2) << 16; }

static uint32_t up(uint32_t x, uint32_t a) { return (x + a - 1u) & ~(a - 1u); }
static uint32_t ssz(const m17s_t *s) { return s->dev->sector_size; }
static uint32_t nsec(const m17s_t *s) { return s->dev->sector_count; }

static bool all_is(const uint8_t *p, uint32_t n, uint8_t v)
{
    for (uint32_t i = 0; i < n; i++) {
        if (p[i] != v) {
            return false;
        }
    }
    return true;
}

/* ---- device access ---- */
static int rd(m17s_t *s, uint32_t off, void *buf, uint32_t n)
{
    s->st.mount_reads += n;
    return s->dev->read(s->dev->ctx, off, buf, n) == 0 ? M17S_OK : M17S_ERR_IO;
}

/* Program, split at page boundaries */
static int pr(m17s_t *s, uint32_t off, const void *buf, uint32_t n)
{
    const uint8_t *p = (const uint8_t *)buf;
    uint32_t pg = s->dev->page_size ? s->dev->page_size : n;
    while (n) {
        uint32_t k = pg - (off % pg);
        k = k < n ? k : n;
        s->st.programs++;
        s->st.bytes_programmed += k;
        if (s->dev->prog(s->dev->ctx, off, p, k) != 0) {
            return M17S_ERR_IO;
        }
        off += k;
        p += k;
        n -= k;
    }
    return M17S_OK;
}

static int blank(m17s_t *s, uint32_t off, uint32_t n, bool *is)
{
    uint8_t b[CHUNK];
    *is = true;
    while (n) {
        uint32_t k = n < CHUNK ? n : CHUNK;
        if (rd(s, off, b, k) != M17S_OK) {
            return M17S_ERR_IO;
        }
        if (!all_is(b, k, 0xFF)) {
            *is = false;
            return M17S_OK;
        }
        off += k;
        n -= k;
    }
    return M17S_OK;
}

/* ---- sizes ---- */
uint32_t m17s_rec_size(const m17s_t *s, uint16_t len)
{
    uint32_t a = s->dev->prog_unit;
    return up(M17S_REC_HDR, a) + up(len, a) + 2u * s->cu;
}

uint16_t m17s_max_payload(const m17s_t *s)
{
    uint32_t room = ssz(s) - s->data0 - m17s_rec_size(s, 0);
    room &= ~(s->dev->prog_unit - 1u);
    return (uint16_t)(room > 0xFFFFu ? 0xFFFFu : room);
}

static unsigned cat_of(const m17s_t *s, uint8_t type, uint8_t ver)
{
    uint8_t t = type == M17S_T_CHUNK ? ver : type;
    for (unsigned i = 0; i < M17S_MAX_CATS && s->cat_type[i]; i++) {
        if (s->cat_type[i] == t) {
            return i;
        }
    }
    return M17S_MAX_CATS;
}

uint32_t m17s_cat_live(const m17s_t *s, uint8_t type)
{
    return s->cat_live[cat_of(s, type, 0)];
}

uint32_t m17s_free_bytes(const m17s_t *s)
{
    return s->live_total >= s->limit ? 0 : s->limit - s->live_total;
}

/* ---- record header ---- */
static void enc_hdr(uint8_t b[M17S_REC_HDR], const rhdr_t *h)
{
    put16(b, M17S_REC_MAGIC);
    b[2] = h->type;
    b[3] = h->ver;
    put32(b + 4, h->id);
    put32(b + 8, h->seq);
    put16(b + 12, h->len);
    b[14] = h->flags;
    b[15] = 0xFF;
    put32(b + 16, h->pcrc);
    put32(b + 20, m17s_crc32(0, b, 20));
}

/* 1 valid, 0 blank, -1 invalid */
static int dec_hdr(const uint8_t b[M17S_REC_HDR], rhdr_t *h)
{
    if (all_is(b, M17S_REC_HDR, 0xFF)) {
        return 0;
    }
    if (get16(b) != M17S_REC_MAGIC || get32(b + 20) != m17s_crc32(0, b, 20)) {
        return -1;
    }
    h->type = b[2];
    h->ver = b[3];
    h->id = get32(b + 4);
    h->seq = get32(b + 8);
    h->len = (uint16_t)get16(b + 12);
    h->flags = b[14];
    h->pcrc = get32(b + 16);
    return 1;
}

static uint32_t off_commit(const m17s_t *s, uint32_t addr, uint16_t len)
{
    return addr + up(M17S_REC_HDR, s->dev->prog_unit) + up(len, s->dev->prog_unit);
}

static int payload_crc(m17s_t *s, uint32_t addr, uint16_t len, uint32_t *crc)
{
    uint8_t b[CHUNK];
    uint32_t o = addr + up(M17S_REC_HDR, s->dev->prog_unit), c = 0;
    while (len) {
        uint32_t k = len < CHUNK ? len : CHUNK;
        if (rd(s, o, b, k) != M17S_OK) {
            return M17S_ERR_IO;
        }
        c = m17s_crc32(c, b, k);
        o += k;
        len = (uint16_t)(len - k);
    }
    *crc = c;
    return M17S_OK;
}

/* State of a record whose header is valid */
static int rec_state(m17s_t *s, uint32_t addr, const rhdr_t *h, bool check_payload)
{
    uint8_t u[2 * 16];
    uint32_t cu = s->cu;
    if (rd(s, off_commit(s, addr, h->len), u, 2u * cu) != M17S_OK) {
        return -1;
    }
    if (!all_is(u, cu, 0x00)) {
        return R_UNCOMMITTED;
    }
    if (check_payload) {
        uint32_t c;
        if (payload_crc(s, addr, h->len, &c) != M17S_OK) {
            return -1;
        }
        if (c != h->pcrc) {
            return R_BADCRC;
        }
    }
    return all_is(u + cu, cu, 0xFF) ? R_LIVE : R_OBSOLETE;
}

/* Where appending may resume in sector i after unreadable bytes found at offset `from`: the first page boundary
 * after the last programmed byte. A program never crosses a page, so a torn program leaves the later pages exactly as
 * the erase left them, and no page that saw a torn program is programmed again before an erase. Returns ssz when the
 * remaining tail cannot hold the smallest record. Without this, every torn write closed its sector for good; with
 * power cuts inside recovery, all sectors could close and the store answered FULL while almost empty (Phase 18B). */
static uint32_t tail_after_garbage(m17s_t *s, uint32_t i, uint32_t from)
{
    uint32_t base = i * ssz(s), pg = s->dev->page_size ? s->dev->page_size : 256u, last = from;
    uint8_t b[CHUNK];
    for (uint32_t o = ssz(s); o > from;) {
        uint32_t k = o - from < CHUNK ? o - from : CHUNK;
        o -= k;
        if (rd(s, base + o, b, k) != M17S_OK) {
            return ssz(s);
        }
        uint32_t j = k;
        while (j && b[j - 1] == 0xFF) {
            j--;
        }
        if (j) {
            last = o + j;
            break;
        }
    }
    uint32_t t = (last + pg - 1u) / pg * pg;
    if (t < from) {
        t = from;
    }
    return t + m17s_rec_size(s, 0) <= ssz(s) ? t : ssz(s);
}

/* ---- sector walk ---- */
typedef int (*walk_fn)(m17s_t *s, void *ctx, const rhdr_t *h, uint32_t addr, int state);

/* Visit the records of sector i. Sets *end to the append offset (ssz when the sector is closed). A header that fails
 * its check is skipped by searching forward for the next valid header (resync), so one damaged record does not hide
 * the records after it. Returns M17S_OK, an error, or the callback's nonzero value. */
static int walk(m17s_t *s, uint32_t i, bool check_payload, bool count, walk_fn fn, void *ctx, uint32_t *end)
{
    uint32_t base = i * ssz(s), o = s->data0, a = s->dev->prog_unit;
    uint8_t b[M17S_REC_HDR];
    rhdr_t h;
    *end = ssz(s);
    while (o + M17S_REC_HDR <= ssz(s)) {
        if (rd(s, base + o, b, M17S_REC_HDR) != M17S_OK) {
            return M17S_ERR_IO;
        }
        int v = dec_hdr(b, &h);
        if (v == 0) {
            *end = o;
            return M17S_OK;
        }
        uint32_t size = v > 0 ? m17s_rec_size(s, h.len) : 0;
        if (v < 0 || o + size > ssz(s)) {
            /* damaged header: search for the next one */
            if (count) {
                s->st.corrupt_records++;
            }
            uint32_t o2 = o + a;
            bool found = false;
            while (o2 + M17S_REC_HDR <= ssz(s)) {
                if (rd(s, base + o2, b, M17S_REC_HDR) != M17S_OK) {
                    return M17S_ERR_IO;
                }
                if (dec_hdr(b, &h) > 0 && o2 + m17s_rec_size(s, h.len) <= ssz(s)) {
                    found = true;
                    break;
                }
                o2 += a;
            }
            if (!found) {
                *end = tail_after_garbage(s, i, o);   /* resume on the next clean page, or closed */
                return M17S_OK;
            }
            if (count) {
                s->st.resyncs++;
            }
            o = o2;
            continue;
        }
        int st = rec_state(s, base + o, &h, check_payload);
        if (st < 0) {
            return M17S_ERR_IO;
        }
        if (count && st == R_UNCOMMITTED) {
            s->st.torn_records++;
        }
        if (count && st == R_BADCRC) {
            s->st.corrupt_records++;
        }
        if (fn) {
            int r = fn(s, ctx, &h, base + o, st);
            if (r) {
                return r;
            }
        }
        o += size;
    }
    if (o + M17S_REC_HDR > ssz(s) && o <= ssz(s)) {
        *end = o;   /* tail too short for another header: effectively full */
    }
    return M17S_OK;
}

/* ---- sector header ---- */
/* Its first 8 bytes: what is the same in every sector of this area */
static void sec_hdr_id(const m17s_t *s, uint8_t b[8])
{
    uint32_t sl = 0;
    while ((1u << sl) < ssz(s)) {
        sl++;
    }
    uint32_t al = 0;
    while ((1u << al) < s->dev->prog_unit) {
        al++;
    }
    put32(b, M17S_SEC_MAGIC);
    b[4] = M17S_FMT;
    b[5] = (uint8_t)al;
    b[6] = (uint8_t)sl;
    b[7] = 0xFF;
}

static void enc_sec_hdr(const m17s_t *s, uint8_t b[32], uint32_t erase, uint32_t seq)
{
    memset(b, 0xFF, 32);
    sec_hdr_id(s, b);
    put32(b + 8, erase);
    put32(b + 12, seq);
    put32(b + 16, 0xFFFFFFFFu);
    put32(b + 20, m17s_crc32(0, b, 20));
}

static int write_sec_hdr(m17s_t *s, uint32_t i, uint32_t erase)
{
    uint8_t b[32];
    enc_sec_hdr(s, b, erase, s->next_seq);
    return pr(s, i * ssz(s), b, up(M17S_SEC_HDR, s->dev->prog_unit));
}

/* Erase sector i, read it back blank (retry once), then write its header. On failure the sector is marked bad. */
static int erase_sec(m17s_t *s, uint32_t i)
{
    for (int tries = 0; tries < 2; tries++) {
        bool is = false;
        s->st.erases++;
        if (tries) {
            s->st.erase_retries++;
        }
        if (s->dev->erase(s->dev->ctx, i) != 0) {
            return M17S_ERR_IO;
        }
        if (blank(s, i * ssz(s), ssz(s), &is) != M17S_OK) {
            return M17S_ERR_IO;
        }
        if (is) {
            s->sec[i].erase++;
            int r = write_sec_hdr(s, i, s->sec[i].erase);
            if (r != M17S_OK) {
                return r;
            }
            s->sec[i].state = S_FREE;
            s->sec[i].woff = (uint16_t)s->data0;
            s->sec[i].live = 0;
            return M17S_OK;
        }
    }
    s->sec[i].state = S_BAD;
    s->st.bad_sectors++;
    return M17S_ERR_IO;
}

static uint32_t good_sectors(const m17s_t *s)
{
    uint32_t n = 0;
    for (uint32_t i = 0; i < nsec(s); i++) {
        n += s->sec[i].state != S_BAD;
    }
    return n;
}

static void set_limit(m17s_t *s)
{
    uint32_t g = good_sectors(s);
    s->limit = g > 2u ? (g - 2u) * (ssz(s) - s->data0) : 0;
}

static uint32_t room(const m17s_t *s)
{
    return s->head == NOHEAD ? 0 : ssz(s) - s->sec[s->head].woff;
}

static void count_free(m17s_t *s)
{
    s->nfree = 0;
    for (uint32_t i = 0; i < nsec(s); i++) {
        s->nfree = (uint16_t)(s->nfree + (s->sec[i].state == S_FREE || s->sec[i].state == S_BLANK));
    }
}

/* Make the least worn free sector the head */
static int take_free(m17s_t *s)
{
    uint32_t best = NOHEAD;
    for (uint32_t i = 0; i < nsec(s); i++) {
        uint8_t t = s->sec[i].state;
        if ((t == S_FREE || t == S_BLANK) && (best == NOHEAD || s->sec[i].erase < s->sec[best].erase)) {
            best = i;
        }
    }
    if (best == NOHEAD) {
        return M17S_ERR_FULL;
    }
    if (s->sec[best].state == S_BLANK) {
        int r = write_sec_hdr(s, best, s->sec[best].erase);
        if (r != M17S_OK) {
            return r;
        }
        s->sec[best].woff = (uint16_t)s->data0;
    }
    if (s->head != NOHEAD) {
        s->sec[s->head].state = S_USED;
    }
    s->sec[best].state = S_HEAD;
    s->head = (uint16_t)best;
    s->nfree--;
    return M17S_OK;
}

/* ---- accounting ---- */
static void acct(m17s_t *s, uint32_t addr, const rhdr_t *h, int sign)
{
    uint32_t size = m17s_rec_size(s, h->len), i = addr / ssz(s);
    unsigned c = cat_of(s, h->type, h->ver);
    if (sign > 0) {
        s->sec[i].live = (uint16_t)(s->sec[i].live + size);
        s->cat_live[c] += size;
        s->live_total += size;
    } else {
        s->sec[i].live = (uint16_t)(s->sec[i].live - size);
        s->cat_live[c] -= size;
        s->live_total -= size;
    }
}

static int obsolete(m17s_t *s, uint32_t addr, const rhdr_t *h)
{
    uint8_t z[16];
    memset(z, 0, sizeof(z));
    int r = pr(s, off_commit(s, addr, h->len) + s->cu, z, s->cu);
    if (r == M17S_OK) {
        acct(s, addr, h, -1);
    }
    return r;
}

/* ---- append ---- */
typedef struct {
    const uint8_t *ram;     /* payload from RAM, or */
    uint32_t from;          /* payload from flash at this record address (GC copy) */
} src_t;

#define NEEDSPACE 1

/* Read a just-written record back (cfg.verify_writes). Out of line so its buffers are not in append's frame. */
M17S_NOINLINE static int verify_rec(m17s_t *s, uint32_t addr, const rhdr_t *h)
{
    rhdr_t g;
    uint8_t hb[M17S_REC_HDR];
    if (rd(s, addr, hb, M17S_REC_HDR) != M17S_OK) {
        return M17S_ERR_IO;
    }
    if (dec_hdr(hb, &g) <= 0 || g.seq != h->seq || rec_state(s, addr, &g, true) != R_LIVE) {
        s->st.verify_failures++;
        s->sec[s->head].woff = (uint16_t)ssz(s);
        return NEEDSPACE;   /* the bad record is not live (or will be resolved as a duplicate): try elsewhere */
    }
    return M17S_OK;
}

/* Write one record at the head. NEEDSPACE when the head cannot take it (the head is then closed if its free space was
 * not blank). */
static int append(m17s_t *s, const rhdr_t *h, const src_t *src, uint32_t *at)
{
    uint32_t size = m17s_rec_size(s, h->len), a = s->dev->prog_unit;
    if (room(s) < size) {
        return NEEDSPACE;
    }
    uint32_t addr = s->head * ssz(s) + s->sec[s->head].woff;
    bool is;
    int r = blank(s, addr, size, &is);
    if (r != M17S_OK) {
        return r;
    }
    if (!is) {
        /* garbage past the last record (a torn write before this mount): resume on the next clean page, or close */
        uint32_t t = tail_after_garbage(s, s->head, s->sec[s->head].woff);
        s->sec[s->head].woff = (uint16_t)(t > s->sec[s->head].woff ? t : ssz(s));
        return NEEDSPACE;
    }
    uint8_t b[CHUNK];
    memset(b, 0xFF, sizeof(b));
    enc_hdr(b, h);
    r = pr(s, addr, b, up(M17S_REC_HDR, a));   /* the header padded to whole program units */
    if (r != M17S_OK) {
        return r;
    }
    uint32_t o = addr + up(M17S_REC_HDR, a), left = h->len, so = src->from + up(M17S_REC_HDR, a);
    while (left) {
        uint32_t k = left < CHUNK ? left : CHUNK;
        if (src->ram) {
            memcpy(b, src->ram + (h->len - left), k);
        } else if (rd(s, so, b, k) != M17S_OK) {
            return M17S_ERR_IO;
        }
        uint32_t kp = up(k, a);
        memset(b + k, 0xFF, kp - k);
        r = pr(s, o, b, kp);
        if (r != M17S_OK) {
            return r;
        }
        o += kp;
        so += k;
        left -= k;
    }
    memset(b, 0, s->cu);
    r = pr(s, off_commit(s, addr, h->len), b, s->cu);
    if (r != M17S_OK) {
        return r;
    }
    s->sec[s->head].woff = (uint16_t)(s->sec[s->head].woff + size);
    if (s->cfg.verify_writes) {
        r = verify_rec(s, addr, h);
        if (r != M17S_OK) {
            return r;
        }
    }
    *at = addr;
    return M17S_OK;
}

/* ---- garbage collection ---- */
static int pick_victim(m17s_t *s)
{
    int best = -1, cold = -1;
    uint32_t emax = 0, emin = 0xFFFFFFFFu;
    for (uint32_t i = 0; i < nsec(s); i++) {
        uint8_t t = s->sec[i].state;
        emax = s->sec[i].erase > emax && t != S_BAD ? s->sec[i].erase : emax;
        if ((t != S_USED && t != S_DIRTY) || i == s->head) {
            continue;
        }
        uint32_t reclaim = ssz(s) - s->data0 - s->sec[i].live;
        if (reclaim && (best < 0 || s->sec[i].live < s->sec[best].live ||
                        (s->sec[i].live == s->sec[best].live && s->sec[i].erase < s->sec[best].erase))) {
            best = (int)i;
        }
        if (s->sec[i].erase < emin) {
            emin = s->sec[i].erase;
            cold = (int)i;
        }
    }
    uint32_t wd = s->cfg.wear_delta ? s->cfg.wear_delta : 16u;
    /* static wear levelling: move cold data off its sector, but only when a free sector can take it. With no free
     * sector (after a power cut) reclaiming space comes first: choosing a cold sector whose data fits nowhere left the
     * store answering FULL while it was almost empty (Phase 18B endurance, seed 3). */
    if (cold >= 0 && emax - emin > wd && (s->nfree >= 1u || s->sec[cold].live <= room(s))) {
        return cold;
    }
    return best;
}

typedef struct {
    int err;
} gcctx_t;

static int gc_copy(m17s_t *s, void *ctx, const rhdr_t *h, uint32_t addr, int state)
{
    gcctx_t *g = (gcctx_t *)ctx;
    if (state != R_LIVE) {
        return 0;
    }
    uint32_t c;
    if (payload_crc(s, addr, h->len, &c) != M17S_OK) {
        g->err = M17S_ERR_IO;
        return 1;
    }
    if (c != h->pcrc) {
        s->st.gc_lost_records++;   /* damaged since mount: dropped, not copied */
        acct(s, addr, h, -1);
        return 0;
    }
    rhdr_t n = *h;
    n.flags = (uint8_t)(n.flags | M17S_F_COPY);
    src_t src = { NULL, addr };
    uint32_t at;
    for (;;) {
        int r = append(s, &n, &src, &at);
        if (r == M17S_OK) {
            break;
        }
        if (r != NEEDSPACE) {
            g->err = r;
            return 1;
        }
        r = take_free(s);   /* the head filled during the copy: may use the last free sector */
        if (r != M17S_OK) {
            g->err = r;
            return 1;
        }
    }
    s->sec[at / ssz(s)].live = (uint16_t)(s->sec[at / ssz(s)].live + m17s_rec_size(s, h->len));
    s->st.gc_copied_records++;
    s->st.gc_copied_bytes += m17s_rec_size(s, h->len);
    return 0;
}

static int gc_one(m17s_t *s, uint32_t v)
{
    gcctx_t g = { M17S_OK };
    uint32_t end;
    s->st.gc_runs++;
    int r = walk(s, v, false, false, gc_copy, &g, &end);
    if (g.err != M17S_OK) {
        return g.err;
    }
    if (r < 0) {
        return r;
    }
    /* every live record of v now has a copy: v's live bytes move to the copies */
    s->sec[v].live = 0;
    r = erase_sec(s, v);
    if (r == M17S_OK) {
        s->nfree++;
    } else {
        set_limit(s);
        count_free(s);
    }
    return r;
}

/* No free sector and the head's tail is too short for the smallest victim: this happens after a power cut that
 * caught the reserve sector half filled (for example by a voice clip whose chunks mount then dropped). Records are
 * ordered by sequence number, not by position, so the head may move to any sector with a clean tail (append checks
 * the tail is blank before programming and closes the sector otherwise). Move it to the sector with the most tail
 * room, if that room holds the smallest victim's live bytes. Returns true if the head moved. */
static bool move_head(m17s_t *s)
{
    uint32_t best = NOHEAD, broom = room(s);
    for (uint32_t i = 0; i < nsec(s); i++) {
        if (s->sec[i].state == S_USED && s->sec[i].woff < ssz(s) && ssz(s) - s->sec[i].woff > broom) {
            best = i;
            broom = ssz(s) - s->sec[i].woff;
        }
    }
    if (best == NOHEAD) {
        return false;
    }
    uint16_t old = s->head;
    if (old != NOHEAD) {
        s->sec[old].state = S_USED;
    }
    s->head = (uint16_t)best;
    s->sec[best].state = S_HEAD;
    int v = pick_victim(s);
    if (v >= 0 && s->sec[v].live <= room(s)) {
        s->st.head_moves++;
        return true;
    }
    /* no gain: put the head back */
    s->sec[best].state = S_USED;
    s->head = old;
    if (old != NOHEAD) {
        s->sec[old].state = S_HEAD;
    }
    return false;
}

/* Make room for size bytes at the head, collecting garbage if needed. Leaves at least one free sector. */
static int ensure(m17s_t *s, uint32_t size)
{
    for (uint32_t it = 0; it < 2u * nsec(s) + 4u; it++) {
        if (room(s) >= size) {
            return M17S_OK;
        }
        if (s->nfree >= 2u) {
            int r = take_free(s);
            if (r != M17S_OK) {
                return r;
            }
            continue;
        }
        int v = pick_victim(s);
        if (v < 0) {
            return M17S_ERR_FULL;
        }
        if (s->sec[v].live > room(s)) {
            if (s->nfree == 0u) {
                if (move_head(s)) {
                    continue;
                }
                return M17S_ERR_FULL;
            }
            int r = take_free(s);
            if (r != M17S_OK) {
                return r;
            }
        }
        int r = gc_one(s, (uint32_t)v);
        if (r != M17S_OK) {
            return r;
        }
    }
    return M17S_ERR_FULL;
}

int m17s_gc_step(m17s_t *s)
{
    if (!s->mounted || s->rdonly) {
        return M17S_ERR_RDONLY;
    }
    int v = pick_victim(s);
    if (v < 0 || s->sec[v].live == ssz(s) - s->data0) {
        return M17S_ERR_NOENT;
    }
    if (s->sec[v].live > room(s)) {
        if (s->nfree < 2u) {
            return M17S_ERR_NOENT;
        }
        int r = take_free(s);
        if (r != M17S_OK) {
            return r;
        }
    }
    return gc_one(s, (uint32_t)v);
}

/* ---- lookup ---- */
typedef struct {
    uint8_t type;
    uint32_t id;
    bool found;
    rhdr_t h;
    uint32_t addr;
} findctx_t;

static int find_fn(m17s_t *s, void *ctx, const rhdr_t *h, uint32_t addr, int state)
{
    (void)s;
    findctx_t *f = (findctx_t *)ctx;
    if (state == R_LIVE && h->type == f->type && h->id == f->id && (!f->found || h->seq > f->h.seq)) {
        f->found = true;
        f->h = *h;
        f->addr = addr;
    }
    return 0;
}

static int find(m17s_t *s, uint8_t type, uint32_t id, rhdr_t *h, uint32_t *addr)
{
    findctx_t f = { type, id, false, { 0 }, 0 };
    for (uint32_t i = 0; i < nsec(s); i++) {
        uint32_t end;
        if (s->sec[i].state == S_FREE || s->sec[i].state == S_BLANK || s->sec[i].state == S_BAD) {
            continue;
        }
        int r = walk(s, i, false, false, find_fn, &f, &end);
        if (r < 0) {
            return r;
        }
    }
    if (!f.found) {
        return M17S_ERR_NOENT;
    }
    *h = f.h;
    *addr = f.addr;
    return M17S_OK;
}

typedef struct {
    uint8_t type;
    uint32_t id, below;
    bool found;
    rhdr_t h;
    uint32_t addr;
} olderctx_t;

static int older_fn(m17s_t *s, void *ctx, const rhdr_t *h, uint32_t addr, int state)
{
    (void)s;
    olderctx_t *f = (olderctx_t *)ctx;
    if (state == R_LIVE && h->type == f->type && h->id == f->id && h->seq < f->below) {
        f->found = true;
        f->h = *h;
        f->addr = addr;
        return 1;
    }
    return 0;
}

/* A live copy of (type, id) with a sequence number below `below` */
static int find_older(m17s_t *s, uint8_t type, uint32_t id, uint32_t below, rhdr_t *h, uint32_t *addr)
{
    olderctx_t f = { type, id, below, false, { 0 }, 0 };
    for (uint32_t i = 0; i < nsec(s) && !f.found; i++) {
        uint32_t end;
        if (s->sec[i].state == S_FREE || s->sec[i].state == S_BLANK || s->sec[i].state == S_BAD) {
            continue;
        }
        int r = walk(s, i, false, false, older_fn, &f, &end);
        if (r < 0) {
            return r;
        }
    }
    if (!f.found) {
        return M17S_ERR_NOENT;
    }
    *h = f.h;
    *addr = f.addr;
    return M17S_OK;
}

static void info_of(m17s_info_t *in, const rhdr_t *h, uint32_t addr)
{
    in->type = h->type;
    in->ver = h->ver;
    in->flags = h->flags;
    in->id = h->id;
    in->seq = h->seq;
    in->len = h->len;
    in->addr = addr;
}

int m17s_find(m17s_t *s, uint8_t type, uint32_t id, m17s_info_t *info)
{
    if (!s->mounted || s->newer || s->foreign) {
        return s->foreign ? M17S_ERR_FOREIGN : M17S_ERR_NEWER;
    }
    rhdr_t h;
    uint32_t a;
    int r = find(s, type, id, &h, &a);
    if (r == M17S_OK && info) {
        info_of(info, &h, a);
    }
    return r;
}

int m17s_read(m17s_t *s, const m17s_info_t *in, void *buf, uint16_t cap)
{
    if (in->len > cap) {
        return M17S_ERR_TOOBIG;
    }
    if (rd(s, in->addr + up(M17S_REC_HDR, s->dev->prog_unit), buf, in->len) != M17S_OK) {
        return M17S_ERR_IO;
    }
    uint8_t hb[M17S_REC_HDR];
    rhdr_t h;
    if (rd(s, in->addr, hb, M17S_REC_HDR) != M17S_OK) {
        return M17S_ERR_IO;
    }
    if (dec_hdr(hb, &h) <= 0 || h.seq != in->seq || m17s_crc32(0, buf, in->len) != h.pcrc) {
        return M17S_ERR_CORRUPT;
    }
    return in->len;
}

int m17s_get(m17s_t *s, uint8_t type, uint32_t id, void *buf, uint16_t cap, uint16_t *len, uint8_t *ver)
{
    m17s_info_t in;
    int r = m17s_find(s, type, id, &in);
    if (r != M17S_OK) {
        return r;
    }
    r = m17s_read(s, &in, buf, cap);
    if (r < 0) {
        return r;
    }
    if (len) {
        *len = in.len;
    }
    if (ver) {
        *ver = in.ver;
    }
    return M17S_OK;
}

typedef struct {
    uint8_t type;
    m17s_iter_cb cb;
    void *ctx;
    int n;
} iterctx_t;

static int iter_fn(m17s_t *s, void *ctx, const rhdr_t *h, uint32_t addr, int state)
{
    (void)s;
    iterctx_t *it = (iterctx_t *)ctx;
    if (state != R_LIVE || (it->type == M17S_T_ANY ? h->type == M17S_T_CHUNK : h->type != it->type)) {
        return 0;
    }
    m17s_info_t in;
    info_of(&in, h, addr);
    it->n++;
    return it->cb(it->ctx, &in) ? 2 : 0;
}

int m17s_iter(m17s_t *s, uint8_t type, m17s_iter_cb cb, void *ctx)
{
    if (!s->mounted || s->newer || s->foreign) {
        return s->foreign ? M17S_ERR_FOREIGN : M17S_ERR_NEWER;
    }
    iterctx_t it = { type, cb, ctx, 0 };
    for (uint32_t i = 0; i < nsec(s); i++) {
        uint32_t end;
        if (s->sec[i].state == S_FREE || s->sec[i].state == S_BLANK || s->sec[i].state == S_BAD) {
            continue;
        }
        int r = walk(s, i, false, false, iter_fn, &it, &end);
        if (r < 0) {
            return r;
        }
        if (r == 2) {
            break;
        }
    }
    return it.n;
}

/* ---- writes ---- */
static int writable(const m17s_t *s)
{
    if (!s->mounted) {
        return M17S_ERR_INVAL;
    }
    if (s->foreign) {
        return M17S_ERR_FOREIGN;
    }
    if (s->newer) {
        return M17S_ERR_NEWER;
    }
    return s->rdonly ? M17S_ERR_RDONLY : M17S_OK;
}

/* 1 when the stored payload at oaddr equals data. Its read buffer lives only here, not in put_rec's frame, which
 * stays on the stack while garbage collection runs (Phase 18B stack reduction). */
M17S_NOINLINE static int same_payload(m17s_t *s, uint32_t oaddr, const void *data, uint16_t len)
{
    uint8_t b[CHUNK];
    uint32_t o = oaddr + up(M17S_REC_HDR, s->dev->prog_unit);
    for (uint32_t k = 0; k < len; k += CHUNK) {
        uint32_t n = len - k < CHUNK ? len - k : CHUNK;
        if (rd(s, o + k, b, n) != M17S_OK) {
            return M17S_ERR_IO;
        }
        if (memcmp(b, (const uint8_t *)data + k, n) != 0) {
            return 0;
        }
    }
    return 1;
}

static int put_rec(m17s_t *s, uint8_t type, uint32_t id, uint8_t ver, uint8_t flags, const void *data, uint16_t len)
{
    int r = writable(s);
    if (r != M17S_OK) {
        return r;
    }
    if (len > m17s_max_payload(s) || (len && !data)) {
        return M17S_ERR_TOOBIG;
    }
    uint32_t size = m17s_rec_size(s, len), crc = m17s_crc32(0, data, len), oaddr = 0, osize = 0;
    rhdr_t old;
    bool have = find(s, type, id, &old, &oaddr) == M17S_OK;
    /* a plain record over a blob's meta would drop F_BLOB and orphan the chunks (see m17s_put). Checked on this
     * lookup instead of a second scan of the area in m17s_put. */
    if (have && !(flags & M17S_F_BLOB) && (old.flags & M17S_F_BLOB)) {
        return M17S_ERR_EXIST;
    }
    if (have) {
        osize = m17s_rec_size(s, old.len);
        if (old.ver == ver && old.len == len && old.pcrc == crc && old.flags == (flags | (old.flags & M17S_F_COPY))) {
            r = same_payload(s, oaddr, data, len);
            if (r < 0) {
                return r;
            }
            if (r) {
                s->st.writes_skipped_same++;
                return M17S_OK;
            }
        }
    }
    unsigned c = cat_of(s, type, ver);
    bool same_cat = have && cat_of(s, old.type, old.ver) == c;
    if (c < M17S_MAX_CATS && s->cat_quota[c] && s->cat_live[c] - (same_cat ? osize : 0) + size > s->cat_quota[c]) {
        return M17S_ERR_QUOTA;
    }
    if (s->live_total - osize + size > s->limit) {
        return M17S_ERR_FULL;
    }
    rhdr_t h = { type, ver, flags, len, id, 0, crc };
    uint32_t at;
    for (int tries = 0;; tries++) {
        r = ensure(s, size);
        if (r != M17S_OK) {
            return r;
        }
        h.seq = s->next_seq;
        src_t src = { (const uint8_t *)data, 0 };
        r = append(s, &h, &src, &at);
        if (r == M17S_OK) {
            break;
        }
        if (r != NEEDSPACE || tries > 4) {
            return r == NEEDSPACE ? M17S_ERR_FULL : r;
        }
    }
    s->next_seq++;
    acct(s, at, &h, +1);
    s->st.user_bytes += len;
    if (have) {
        /* garbage collection may have moved the old copy: look it up again (any live copy older than the new one) */
        rhdr_t o2;
        uint32_t a2;
        while (find_older(s, type, id, h.seq, &o2, &a2) == M17S_OK) {
            r = obsolete(s, a2, &o2);
            if (r != M17S_OK) {
                return r;
            }
        }
    }
    return M17S_OK;
}

int m17s_put(m17s_t *s, uint8_t type, uint32_t id, uint8_t ver, const void *data, uint16_t len)
{
    if (type == M17S_T_NONE || type == M17S_T_CHUNK || type == M17S_T_ANY) {
        return M17S_ERR_INVAL;
    }
    /* Phase 18B: a plain put over a blob's meta record would drop F_BLOB and orphan the blob's chunks (lost at the
     * next mount). Refused: use m17s_blob_set_meta to change a blob's meta, m17s_blob_del to delete it. */
    return put_rec(s, type, id, ver, 0, data, len);   /* refuses a blob's meta record (M17S_ERR_EXIST) */
}

int m17s_del(m17s_t *s, uint8_t type, uint32_t id)
{
    int r = writable(s);
    if (r != M17S_OK) {
        return r;
    }
    rhdr_t h;
    uint32_t a;
    r = find(s, type, id, &h, &a);
    if (r != M17S_OK) {
        return r;
    }
    if (h.flags & M17S_F_BLOB) {
        return m17s_blob_del(s, type, id);
    }
    do {
        r = obsolete(s, a, &h);
        if (r != M17S_OK) {
            return r;
        }
    } while (find(s, type, id, &h, &a) == M17S_OK);   /* a duplicate left by a read-only mount, if any */
    return M17S_OK;
}

/* ---- blobs ---- */
#define BLOB_HDR 10u   /* chunks u16, total u32, crc u32 */

int m17s_blob_begin(m17s_t *s, uint8_t meta_type, uint32_t id)
{
    int r = writable(s);
    if (r != M17S_OK) {
        return r;
    }
    if (s->blob_id) {
        return M17S_ERR_BUSY;
    }
    if (id == 0 || id >= (1u << 24) || meta_type == M17S_T_NONE || meta_type >= M17S_T_CHUNK) {
        return M17S_ERR_INVAL;
    }
    rhdr_t h;
    uint32_t a;
    if (find(s, meta_type, id, &h, &a) == M17S_OK) {
        return M17S_ERR_EXIST;
    }
    s->blob_id = id;
    s->blob_type = meta_type;
    s->blob_chunks = 0;
    s->blob_total = 0;
    s->blob_crc = 0;
    return M17S_OK;
}

int m17s_blob_append(m17s_t *s, const void *data, uint16_t len)
{
    if (!s->blob_id) {
        return M17S_ERR_INVAL;
    }
    if (s->blob_chunks >= 255u || len == 0) {
        return M17S_ERR_TOOBIG;
    }
    int r = put_rec(s, M17S_T_CHUNK, s->blob_id << 8 | s->blob_chunks, s->blob_type, 0, data, len);
    if (r != M17S_OK) {
        return r;
    }
    s->blob_chunks++;
    s->blob_total += len;
    s->blob_crc = m17s_crc32(s->blob_crc, data, len);
    return M17S_OK;
}

int m17s_blob_commit(m17s_t *s, uint8_t ver, const void *meta, uint16_t meta_len)
{
    if (!s->blob_id) {
        return M17S_ERR_INVAL;
    }
    uint8_t b[256];
    if (meta_len > sizeof(b) - BLOB_HDR) {
        return M17S_ERR_TOOBIG;
    }
    put16(b, s->blob_chunks);
    put32(b + 2, s->blob_total);
    put32(b + 6, s->blob_crc);
    if (meta_len) {
        memcpy(b + BLOB_HDR, meta, meta_len);
    }
    int r = put_rec(s, s->blob_type, s->blob_id, ver, M17S_F_BLOB, b, (uint16_t)(BLOB_HDR + meta_len));
    if (r == M17S_OK) {
        s->blob_id = 0;
    }
    return r;
}

static int drop_chunks(m17s_t *s, uint8_t type, uint32_t id, unsigned n)
{
    for (unsigned k = 0; k < n; k++) {
        rhdr_t h;
        uint32_t a;
        while (find(s, M17S_T_CHUNK, id << 8 | k, &h, &a) == M17S_OK) {
            if (h.ver != type) {
                break;
            }
            int r = obsolete(s, a, &h);
            if (r != M17S_OK) {
                return r;
            }
        }
    }
    return M17S_OK;
}

int m17s_blob_abort(m17s_t *s)
{
    if (!s->blob_id) {
        return M17S_ERR_INVAL;
    }
    int r = drop_chunks(s, s->blob_type, s->blob_id, s->blob_chunks);
    s->blob_id = 0;
    return r;
}

static int blob_meta(m17s_t *s, uint8_t type, uint32_t id, uint16_t *n, uint32_t *total, uint32_t *crc)
{
    m17s_info_t in;
    uint8_t b[BLOB_HDR];
    int r = m17s_find(s, type, id, &in);
    if (r != M17S_OK) {
        return r;
    }
    if (!(in.flags & M17S_F_BLOB) || in.len < BLOB_HDR) {
        return M17S_ERR_INVAL;
    }
    if (rd(s, in.addr + up(M17S_REC_HDR, s->dev->prog_unit), b, BLOB_HDR) != M17S_OK) {
        return M17S_ERR_IO;
    }
    *n = (uint16_t)get16(b);
    *total = get32(b + 2);
    *crc = get32(b + 6);
    return M17S_OK;
}

int m17s_blob_size(m17s_t *s, uint8_t type, uint32_t id, uint32_t *total)
{
    uint16_t n;
    uint32_t crc;
    return blob_meta(s, type, id, &n, total, &crc);
}

int m17s_blob_read(m17s_t *s, uint8_t type, uint32_t id, uint32_t off, void *buf, uint32_t len)
{
    uint16_t n;
    uint32_t total, crc, pos = 0;
    int r = blob_meta(s, type, id, &n, &total, &crc);
    if (r != M17S_OK) {
        return r;
    }
    if (off > total || len > total - off) {
        return M17S_ERR_INVAL;
    }
    uint8_t *out = (uint8_t *)buf;
    for (unsigned k = 0; k < n && len; k++) {
        rhdr_t h;
        uint32_t a;
        r = find(s, M17S_T_CHUNK, id << 8 | k, &h, &a);
        if (r != M17S_OK || h.ver != type) {
            return M17S_ERR_CORRUPT;
        }
        uint32_t c;
        if (payload_crc(s, a, h.len, &c) != M17S_OK) {
            return M17S_ERR_IO;
        }
        if (c != h.pcrc) {
            return M17S_ERR_CORRUPT;
        }
        if (off < pos + h.len) {
            uint32_t from = off > pos ? off - pos : 0, k2 = h.len - from;
            k2 = k2 < len ? k2 : len;
            if (rd(s, a + up(M17S_REC_HDR, s->dev->prog_unit) + from, out, k2) != M17S_OK) {
                return M17S_ERR_IO;
            }
            out += k2;
            len -= k2;
            off += k2;
        }
        pos += h.len;
    }
    return len ? M17S_ERR_CORRUPT : M17S_OK;
}

int m17s_blob_set_meta(m17s_t *s, uint8_t type, uint32_t id, uint8_t ver, const void *meta, uint16_t meta_len)
{
    uint16_t n;
    uint32_t total, crc;
    int r = blob_meta(s, type, id, &n, &total, &crc);
    if (r != M17S_OK) {
        return r;
    }
    uint8_t b[256];
    if (meta_len > sizeof(b) - BLOB_HDR || (meta_len && !meta)) {
        return M17S_ERR_TOOBIG;
    }
    put16(b, n);   /* the blob header is kept: the chunks stay the blob's */
    put32(b + 2, total);
    put32(b + 6, crc);
    if (meta_len) {
        memcpy(b + BLOB_HDR, meta, meta_len);
    }
    return put_rec(s, type, id, ver, M17S_F_BLOB, b, (uint16_t)(BLOB_HDR + meta_len));
}

int m17s_blob_del(m17s_t *s, uint8_t type, uint32_t id)
{
    int r = writable(s);
    if (r != M17S_OK) {
        return r;
    }
    uint16_t n;
    uint32_t total, crc;
    r = blob_meta(s, type, id, &n, &total, &crc);
    if (r != M17S_OK) {
        return r;
    }
    rhdr_t h;
    uint32_t a;
    /* the meta record first: a cut after it leaves orphan chunks, which the next mount drops */
    while (find(s, type, id, &h, &a) == M17S_OK) {
        r = obsolete(s, a, &h);
        if (r != M17S_OK) {
            return r;
        }
    }
    return drop_chunks(s, type, id, n);
}

/* ---- mount ---- */
typedef struct {
    uint32_t id, seq, addr;
    uint8_t type, flags;
    uint16_t pad;
} ent_t;

typedef struct {
    uint32_t maxseq, nrec, nlive;
    bool any;
} mctx_t;

static int mount_fn(m17s_t *s, void *ctx, const rhdr_t *h, uint32_t addr, int state)
{
    mctx_t *m = (mctx_t *)ctx;
    m->any = true;
    if (h->seq > m->maxseq) {
        m->maxseq = h->seq;
    }
    if (state == R_LIVE || state == R_OBSOLETE) {
        m->nrec++;
    }
    if (state == R_LIVE) {
        m->nlive++;
        acct(s, addr, h, +1);
    }
    return 0;
}

static uint32_t khash(uint8_t type, uint32_t id)
{
    uint32_t x = id * 2654435761u ^ (uint32_t)type * 40503u;
    return x ^ (x >> 15);
}

typedef struct {
    ent_t *e;
    uint32_t cap, n, P, p;
    bool overflow;
} ddctx_t;

static int dd_fn(m17s_t *s, void *ctx, const rhdr_t *h, uint32_t addr, int state)
{
    (void)s;
    ddctx_t *d = (ddctx_t *)ctx;
    if (state != R_LIVE || khash(h->type, h->id) % d->P != d->p) {
        return 0;
    }
    if (d->n == d->cap) {
        d->overflow = true;
        return 1;
    }
    ent_t *e = &d->e[d->n++];
    e->id = h->id;
    e->seq = h->seq;
    e->addr = addr;
    e->type = h->type;
    e->flags = h->flags;
    return 0;
}

/* a before b: by key, then newest first, then the garbage collector's copy first */
static bool ent_lt(const ent_t *a, const ent_t *b)
{
    if (a->type != b->type) {
        return a->type < b->type;
    }
    if (a->id != b->id) {
        return a->id < b->id;
    }
    if (a->seq != b->seq) {
        return a->seq > b->seq;
    }
    return (a->flags & M17S_F_COPY) > (b->flags & M17S_F_COPY);
}

static void ent_sort(ent_t *e, uint32_t n)
{
    for (uint32_t gap = n / 2u; gap; gap /= 2u) {   /* Shell sort: small code, no recursion */
        for (uint32_t i = gap; i < n; i++) {
            ent_t t = e[i];
            uint32_t j = i;
            while (j >= gap && ent_lt(&t, &e[j - gap])) {
                e[j] = e[j - gap];
                j -= gap;
            }
            e[j] = t;
        }
    }
}

static int walk_all(m17s_t *s, walk_fn fn, void *ctx)
{
    for (uint32_t i = 0; i < nsec(s); i++) {
        uint32_t end;
        uint8_t t = s->sec[i].state;
        if (t == S_FREE || t == S_BLANK || t == S_BAD) {
            continue;
        }
        int r = walk(s, i, false, false, fn, ctx, &end);
        if (r < 0) {
            return r;
        }
        if (r) {
            return r;
        }
    }
    return M17S_OK;
}

static int reread_obsolete(m17s_t *s, uint32_t addr)
{
    uint8_t hb[M17S_REC_HDR];
    rhdr_t h;
    if (rd(s, addr, hb, M17S_REC_HDR) != M17S_OK || dec_hdr(hb, &h) <= 0) {
        return M17S_ERR_IO;
    }
    return obsolete(s, addr, &h);
}

/* Resolve keys with more than one live record, in hash partitions that fit the work buffer */
static int dedupe(m17s_t *s, uint32_t nlive)
{
    ddctx_t d;
    d.e = (ent_t *)s->cfg.work;
    d.cap = s->cfg.work_size / (uint32_t)sizeof(ent_t);
    if (nlive < 2u) {
        return M17S_OK;
    }
    d.P = (nlive * 4u / 3u + d.cap - 1u) / d.cap;
    d.P = d.P ? d.P : 1u;
    for (d.p = 0; d.p < d.P;) {
        d.n = 0;
        d.overflow = false;
        int r = walk_all(s, dd_fn, &d);
        if (r < 0) {
            return r;
        }
        if (d.overflow) {
            d.P *= 2u;   /* an unlucky partition: start again with smaller ones */
            d.p = 0;
            continue;
        }
        ent_sort(d.e, d.n);
        for (uint32_t i = 1; i < d.n; i++) {
            if (d.e[i].type == d.e[i - 1u].type && d.e[i].id == d.e[i - 1u].id) {
                r = reread_obsolete(s, d.e[i].addr);
                if (r != M17S_OK) {
                    return r;
                }
                s->st.dup_resolved++;
                d.e[i].type = d.e[i - 1u].type;   /* stays in the run */
                d.e[i].id = d.e[i - 1u].id;
            }
        }
        d.p++;
    }
    return M17S_OK;
}

typedef struct {
    ent_t *e;
    uint32_t cap, n;
    bool overflow;
    int err;
} orctx_t;

static int meta_fn(m17s_t *s, void *ctx, const rhdr_t *h, uint32_t addr, int state)
{
    (void)s;
    orctx_t *o = (orctx_t *)ctx;
    if (state != R_LIVE || !(h->flags & M17S_F_BLOB)) {
        return 0;
    }
    if (o->n == o->cap) {
        o->overflow = true;
        return 1;
    }
    o->e[o->n].type = h->type;
    o->e[o->n].id = h->id;
    o->e[o->n].seq = 0;
    o->e[o->n].flags = 0;
    o->e[o->n].addr = addr;
    o->n++;
    return 0;
}

static bool have_meta(m17s_t *s, orctx_t *o, uint8_t type, uint32_t id)
{
    if (o->overflow) {
        rhdr_t h;
        uint32_t a;
        return find(s, type, id, &h, &a) == M17S_OK && (h.flags & M17S_F_BLOB);
    }
    uint32_t lo = 0, hi = o->n;
    ent_t k = { id, 0, 0, type, 0, 0 };
    while (lo < hi) {
        uint32_t mid = (lo + hi) / 2u;
        if (ent_lt(&o->e[mid], &k)) {
            lo = mid + 1u;
        } else {
            hi = mid;
        }
    }
    return lo < o->n && o->e[lo].type == type && o->e[lo].id == id;
}

static int orphan_fn(m17s_t *s, void *ctx, const rhdr_t *h, uint32_t addr, int state)
{
    orctx_t *o = (orctx_t *)ctx;
    if (state != R_LIVE || h->type != M17S_T_CHUNK || have_meta(s, o, h->ver, h->id >> 8)) {
        return 0;
    }
    int r = obsolete(s, addr, h);
    if (r != M17S_OK) {
        o->err = r;
        return 1;
    }
    s->st.orphans_dropped++;
    return 0;
}

static int drop_orphans(m17s_t *s)
{
    orctx_t o = { (ent_t *)s->cfg.work, s->cfg.work_size / (uint32_t)sizeof(ent_t), 0, false, M17S_OK };
    int r = walk_all(s, meta_fn, &o);
    if (r < 0) {
        return r;
    }
    if (!o.overflow) {
        ent_sort(o.e, o.n);
    }
    r = walk_all(s, orphan_fn, &o);
    return r < 0 ? r : o.err;
}

static int check_geometry(const m17s_dev_t *d, const m17s_cfg_t *c)
{
    uint32_t z = d->sector_size, u = d->prog_unit;
    if (!d->read || !d->prog || !d->erase || z < 512u || z > 32768u || (z & (z - 1u)) || d->sector_count < 3u ||
        d->sector_count > M17S_MAX_SECTORS || (u != 1u && u != 2u && u != 4u && u != 8u && u != 16u) ||
        (d->page_size && ((d->page_size & (d->page_size - 1u)) || d->page_size < u)) || !c || !c->work ||
        c->work_size < 512u || ((uintptr_t)c->work & 3u)) {
        return M17S_ERR_INVAL;
    }
    return M17S_OK;
}

static void setup(m17s_t *s, const m17s_dev_t *dev, const m17s_cfg_t *cfg)
{
    memset(s, 0, sizeof(*s));
    s->dev = dev;
    s->cfg = *cfg;
    s->data0 = up(M17S_REC_HDR, dev->prog_unit);
    s->cu = dev->prog_unit < 4u ? 4u : dev->prog_unit;
    s->head = NOHEAD;
    s->rdonly = cfg->read_only;
    for (unsigned i = 0; cfg->cats && i < M17S_MAX_CATS && cfg->cats[i].type; i++) {
        s->cat_type[i] = cfg->cats[i].type;
        s->cat_quota[i] = cfg->cats[i].quota;
    }
}

/* The very first header of a new area was cut off, before any header was complete. That header is known to the last byte: erase count
 * and sequence are 0 and 1 (first use), 1 and 0 (format) or 1 and 1 (a repaired sector). Ours is only an area that is blank except for such headers, where every programmed bit is one
 * that this header programs too, and where at least one has its magic begun: programming only clears bits, a cut erase only sets them back.
 * Anything else is someone else's data and is not touched (S8-69). Nothing of ours can be lost: no record was ever complete.
 * What stays open: foreign data that is nothing but a part of exactly this header, 24 bytes in a blank area, cannot be told from it. */
static int torn_first_header(m17s_t *s, bool *is)
{
    uint8_t want[32], b[M17S_SEC_HDR];
    bool begun = false;
    *is = false;
    for (uint32_t i = 0; i < nsec(s); i++) {
        if (s->sec[i].state == S_BLANK) {
            continue;
        }
        if (rd(s, i * ssz(s), b, M17S_SEC_HDR) != M17S_OK) {
            return M17S_ERR_IO;
        }
        bool fits = false;
        for (uint32_t v = 1; v < 4u && !fits; v++) {
            enc_sec_hdr(s, want, v >> 1, v & 1u);
            fits = true;
            for (uint32_t k = 0; k < M17S_SEC_HDR; k++) {
                fits = fits && (b[k] & want[k]) == want[k];
            }
        }
        if (!fits) {
            return M17S_OK;
        }
        bool rest;
        if (blank(s, i * ssz(s) + M17S_SEC_HDR, ssz(s) - M17S_SEC_HDR, &rest) != M17S_OK) {
            return M17S_ERR_IO;
        }
        if (!rest) {
            return M17S_OK;
        }
        begun = begun || !all_is(b, 4, 0xFF);
    }
    *is = begun;
    return M17S_OK;
}

/* Before sector i is erased: some other sector must say that the area is ours, or a cut in this erase leaves only fragments that
 * nobody can tell from foreign data (S8-68). A blank sector gets its header now instead of later. */
static int claim_before_erase(m17s_t *s, uint32_t i)
{
    uint32_t b = NOHEAD;
    for (uint32_t k = 0; k < nsec(s); k++) {
        uint8_t t = s->sec[k].state;
        if (k != i && (t == S_FREE || t == S_USED || t == S_HEAD)) {
            return M17S_OK;
        }
        if (t == S_BLANK && b == NOHEAD) {
            b = k;
        }
    }
    if (b == NOHEAD) {
        return M17S_OK;
    }
    int r = write_sec_hdr(s, b, s->sec[b].erase);
    if (r == M17S_OK) {
        s->sec[b].state = S_FREE;
        s->sec[b].woff = (uint16_t)s->data0;
    }
    return r;
}

int m17s_mount(m17s_t *s, const m17s_dev_t *dev, const m17s_cfg_t *cfg)
{
    if (!s || !dev || check_geometry(dev, cfg) != M17S_OK) {
        return M17S_ERR_INVAL;
    }
    setup(s, dev, cfg);
    s->st.mounts = 1;
    bool any_hdr = false, any_rec = false, any_dirty = false;
    uint32_t emax = 0, maxseq = 0, headseq = 0, nlive = 0;
    uint8_t hb[M17S_SEC_HDR];
    uint8_t al = 0, sl = 0;
    while ((1u << al) < dev->prog_unit) {
        al++;
    }
    while ((1u << sl) < dev->sector_size) {
        sl++;
    }
    for (uint32_t i = 0; i < nsec(s); i++) {
        if (rd(s, i * ssz(s), hb, M17S_SEC_HDR) != M17S_OK) {
            return M17S_ERR_IO;
        }
        if (all_is(hb, M17S_SEC_HDR, 0xFF)) {
            s->sec[i].state = S_BLANK;
        } else if (get32(hb) == M17S_SEC_MAGIC && get32(hb + 20) == m17s_crc32(0, hb, 20)) {
            if (hb[4] > M17S_FMT) {
                s->newer = true;
            } else if (hb[5] != al || hb[6] != sl) {
                s->foreign = true;   /* written with another geometry: not ours to interpret */
            }
            any_hdr = true;
            s->sec[i].state = S_FREE;
            s->sec[i].erase = get32(hb + 8);
            emax = s->sec[i].erase > emax ? s->sec[i].erase : emax;
            maxseq = get32(hb + 12) > maxseq ? get32(hb + 12) : maxseq;
        } else {
            s->sec[i].state = S_DIRTY;
        }
    }
    if (s->newer || s->foreign) {
        s->mounted = true;
        s->rdonly = true;
        return s->newer ? M17S_ERR_NEWER : M17S_ERR_FOREIGN;
    }
    for (uint32_t i = 0; i < nsec(s); i++) {
        mctx_t m = { 0, 0, 0, false };
        uint32_t end;
        int r = walk(s, i, true, true, mount_fn, &m, &end);
        if (r < 0) {
            return r;
        }
        s->sec[i].woff = (uint16_t)(end > 0xFFFFu ? 0xFFFFu : end);
        if (end == ssz(s) && ssz(s) > 0xFFFFu) {
            s->sec[i].woff = 0xFFFFu;
        }
        nlive += m.nlive;
        any_rec = any_rec || m.nrec;
        if (m.maxseq > maxseq) {
            maxseq = m.maxseq;
        }
        uint8_t *t = &s->sec[i].state;
        if (*t == S_BLANK) {
            bool is;
            if (blank(s, i * ssz(s), ssz(s), &is) != M17S_OK) {
                return M17S_ERR_IO;
            }
            if (!is) {
                *t = S_DIRTY;
            }
        }
        if (*t == S_DIRTY) {
            any_dirty = true;
            s->st.dirty_sectors++;
            s->sec[i].woff = (uint16_t)ssz(s);   /* never appended to before an erase */
        } else if (*t == S_FREE && (m.any || end != s->data0)) {
            *t = S_USED;
            if (m.any && m.maxseq >= headseq) {
                headseq = m.maxseq;
                s->head = (uint16_t)i;
            }
        }
    }
    bool ours = false;
    if (any_dirty && !any_hdr && !any_rec && torn_first_header(s, &ours) != M17S_OK) {
        return M17S_ERR_IO;
    }
    if (any_dirty && !any_hdr && !any_rec && !ours) {
        s->foreign = true;   /* bytes that are not ours and nothing of ours: someone else's data */
        s->mounted = true;
        s->rdonly = true;
        return M17S_ERR_FOREIGN;
    }
    for (uint32_t i = 0; i < nsec(s); i++) {
        if (s->sec[i].state == S_BLANK || s->sec[i].state == S_DIRTY) {
            s->sec[i].erase = emax;   /* the header is gone: assume the most worn (conservative) */
        }
    }
    if (s->head != NOHEAD) {
        s->sec[s->head].state = S_HEAD;
    }
    s->next_seq = maxseq + 1u;
    set_limit(s);
    count_free(s);
    s->mounted = true;
    if (s->rdonly) {
        return M17S_OK;
    }
    int r = dedupe(s, nlive);
    if (r != M17S_OK) {
        return r;
    }
    r = drop_orphans(s);
    if (r != M17S_OK) {
        return r;
    }
    /* first the sectors without a header of ours, then those with one: the last header is never the first to go */
    for (uint32_t n = 0; n < 2u * nsec(s); n++) {
        uint32_t i = n % nsec(s);
        /* a used sector whose records are all dead is garbage too (not the head: appending continues there) */
        if (n >= nsec(s) && s->sec[i].state == S_USED && s->sec[i].live == 0 && i != s->head) {
            s->sec[i].state = S_DIRTY;
        }
        if (s->sec[i].state == S_DIRTY && s->sec[i].live == 0) {
            r = claim_before_erase(s, i);
            if (r != M17S_OK) {
                return r;
            }
            r = erase_sec(s, i);
            if (r != M17S_OK && s->sec[i].state != S_BAD) {
                return r;
            }
        }
    }
    set_limit(s);
    count_free(s);
    /* restore the free sector garbage collection needs (a cut inside a collection can leave none) */
    for (uint32_t it = 0; s->nfree == 0u && it < nsec(s); it++) {
        int v = pick_victim(s);
        if (v >= 0 && s->sec[v].live > room(s) && move_head(s)) {
            v = pick_victim(s);
        }
        if (v < 0 || s->sec[v].live > room(s)) {
            break;
        }
        r = gc_one(s, (uint32_t)v);
        if (r != M17S_OK) {
            return r;
        }
    }
    return M17S_OK;
}

int m17s_format(m17s_t *s, const m17s_dev_t *dev, const m17s_cfg_t *cfg)
{
    if (!s || !dev || check_geometry(dev, cfg) != M17S_OK || cfg->read_only) {
        return M17S_ERR_INVAL;
    }
    setup(s, dev, cfg);
    uint8_t hb[M17S_SEC_HDR];
    for (uint32_t i = 0; i < nsec(s); i++) {
        if (rd(s, i * ssz(s), hb, M17S_SEC_HDR) == M17S_OK && get32(hb) == M17S_SEC_MAGIC &&
            get32(hb + 20) == m17s_crc32(0, hb, 20)) {
            s->sec[i].erase = get32(hb + 8);   /* keep the wear history */
        }
        int r = erase_sec(s, i);
        if (r != M17S_OK && s->sec[i].state != S_BAD) {
            return r;
        }
    }
    m17s_stats_t keep = s->st;
    int r = m17s_mount(s, dev, cfg);
    keep.mounts = 1;
    keep.mount_reads = s->st.mount_reads;
    s->st = keep;
    return r;
}

/* ---- consistency check (tests; left out of embedded builds with M17S_NO_CHECK) ---- */
#ifndef M17S_NO_CHECK
typedef struct {
    uint32_t live[M17S_MAX_SECTORS];
    uint32_t cat[M17S_MAX_CATS + 1];
    uint32_t total;
    int bad;
} chkctx_t;

static int chk_fn(m17s_t *s, void *ctx, const rhdr_t *h, uint32_t addr, int state)
{
    chkctx_t *c = (chkctx_t *)ctx;
    if (state != R_LIVE) {
        return 0;
    }
    uint32_t size = m17s_rec_size(s, h->len);
    c->live[addr / ssz(s)] += size;
    c->cat[cat_of(s, h->type, h->ver)] += size;
    c->total += size;
    rhdr_t o;
    uint32_t a;
    if (find_older(s, h->type, h->id, h->seq, &o, &a) == M17S_OK) {
        c->bad |= 1;   /* two live records for one key */
    }
    return 0;
}

int m17s_check(m17s_t *s)
{
    static chkctx_t c;   /* tests only: keeps the stack small */
    memset(&c, 0, sizeof(c));
    if (!s->mounted || s->foreign || s->newer) {
        return 0;
    }
    for (uint32_t i = 0; i < nsec(s); i++) {
        uint32_t end;
        uint8_t t = s->sec[i].state;
        if (t == S_BAD) {
            continue;
        }
        if (t == S_FREE) {
            bool is;
            if (blank(s, i * ssz(s) + s->data0, ssz(s) - s->data0, &is) != M17S_OK || !is) {
                c.bad |= 2;
            }
            continue;
        }
        if (t == S_BLANK) {
            continue;
        }
        if (walk(s, i, true, false, chk_fn, &c, &end) < 0) {
            return -1;
        }
    }
    for (uint32_t i = 0; i < nsec(s); i++) {
        if (s->sec[i].state != S_BAD && c.live[i] != s->sec[i].live) {
            c.bad |= 4;
        }
    }
    for (unsigned i = 0; i <= M17S_MAX_CATS; i++) {
        if (c.cat[i] != s->cat_live[i]) {
            c.bad |= 8;
        }
    }
    if (c.total != s->live_total) {
        c.bad |= 16;
    }
    uint32_t nf = 0;
    for (uint32_t i = 0; i < nsec(s); i++) {
        nf += s->sec[i].state == S_FREE || s->sec[i].state == S_BLANK;
    }
    if (nf != s->nfree) {
        c.bad |= 32;
    }
    return c.bad;
}
#endif /* M17S_NO_CHECK */
