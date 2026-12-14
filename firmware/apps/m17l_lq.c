/* SPDX-License-Identifier: MIT */
/* M17Link link quality (m17l_lq.h) */
#include "m17l_lq.h"

#include <string.h>

/* One core: the reader only needs the compiler not to move its copy across the sequence reads. The firmware is built
   with GCC; other compilers (MSVC, for the host unit tests) get no barrier, which single-threaded tests do not need */
#if defined(__GNUC__)
#define BARRIER() __asm__ volatile("" ::: "memory")
#else
#define BARRIER() do { } while (0)
#endif
#define NO_CBR 0xFFFFu

static void sat16(uint16_t *v, uint32_t add)
{
    uint32_t s = (uint32_t)*v + add;
    *v = s > 0xFFFFu ? 0xFFFFu : (uint16_t)s;
}

static void sat32(uint32_t *v, uint32_t add)
{
    *v = *v > 0xFFFFFFFFu - add ? 0xFFFFFFFFu : *v + add;
}

/* a long transmission: halve every counter together, so ratios hold and new frames keep counting (Phase 9.7) */
static void rescale(m17l_lq_tx_t *c)
{
    c->frames >>= 1;
    c->frames_bad >>= 1;            /* floor on both: frames_bad <= frames still holds */
    c->lich_bad >>= 1;
    c->fn_missing >>= 1;
    c->bits_corrected >>= 1;
    c->rssi_sum /= 2;
    c->rssi_n >>= 1;
    c->flags |= M17L_LQ_F_SCALED;
}

static void wbegin(m17l_lq_t *q) { q->seq++; BARRIER(); }
static void wend(m17l_lq_t *q) { BARRIER(); q->seq++; }

void m17l_lq_init(m17l_lq_t *q)
{
    memset(q, 0, sizeof *q);
    for (unsigned i = 0; i < M17L_LQ_STATIONS; i++) {
        q->st[i].rssi_avg = M17L_LQ_RSSI_NONE;
        q->st[i].cbr_avg_ppm = NO_CBR;
    }
}

static m17l_lq_station_t *find(m17l_lq_t *q, uint64_t src)
{
    for (unsigned i = 0; i < M17L_LQ_STATIONS; i++)
        if (q->st[i].heard_ms != 0 && q->st[i].last.src == src && (q->st[i].last.flags & M17L_LQ_F_SRC))
            return &q->st[i];
    return NULL;
}

static m17l_lq_station_t *find_or_add(m17l_lq_t *q, uint64_t src, uint32_t now)
{
    m17l_lq_station_t *s = find(q, src);
    if (s != NULL)
        return s;
    s = &q->st[0];
    for (unsigned i = 1; i < M17L_LQ_STATIONS && s->heard_ms != 0; i++)
        if (q->st[i].heard_ms == 0 || (int32_t)(q->st[i].heard_ms - s->heard_ms) < 0)
            s = &q->st[i];          /* an empty slot, else the station heard longest ago */
    memset(s, 0, sizeof *s);
    s->last.src = src;
    s->last.flags = M17L_LQ_F_SRC;
    s->last.rssi_min = s->last.rssi_max = s->last.rssi_last = M17L_LQ_RSSI_NONE;
    s->rssi_avg = M17L_LQ_RSSI_NONE;
    s->cbr_avg_ppm = NO_CBR;
    s->heard_ms = now ? now : 1u;   /* 0 marks an empty slot */
    return s;
}

int16_t m17l_lq_rssi_avg(const m17l_lq_tx_t *t)
{
    return t->rssi_n != 0 ? (int16_t)(t->rssi_sum / (int32_t)t->rssi_n) : M17L_LQ_RSSI_NONE;
}

uint32_t m17l_lq_cbr_ppm(const m17l_lq_tx_t *t)
{
    uint32_t good = (uint32_t)t->frames - t->frames_bad;
    if (good == 0)
        return UINT32_MAX;
    return (uint32_t)(((uint64_t)t->bits_corrected * 1000000u) / ((uint64_t)good * M17L_LQ_CODED_BITS));
}

/* the current transmission ends: its summary goes to its station (or counts as unattributed) */
static void close_cur(m17l_lq_t *q, bool eos)
{
    m17l_lq_tx_t *c = &q->cur;
    if (!(c->flags & M17L_LQ_F_OPEN))
        return;
    c->flags = (uint8_t)((c->flags & ~M17L_LQ_F_OPEN) | (eos ? M17L_LQ_F_EOS : 0u));
    q->have_fn = false;
    sat32(&q->transmissions, 1);
    if (!(c->flags & M17L_LQ_F_SRC)) {
        sat32(&q->unattributed, 1);
        return;
    }
    m17l_lq_station_t *s = find_or_add(q, c->src, c->last_ms);
    s->last = *c;
    if ((int32_t)(c->last_ms - s->heard_ms) > 0)
        s->heard_ms = c->last_ms;
    sat16(&s->transmissions, 1);
    int16_t r = m17l_lq_rssi_avg(c);
    if (r != M17L_LQ_RSSI_NONE)
        s->rssi_avg = s->rssi_avg == M17L_LQ_RSSI_NONE ? r : (int16_t)(s->rssi_avg + (r - s->rssi_avg) / 4);
    uint32_t cbr = m17l_lq_cbr_ppm(c);
    if (cbr != UINT32_MAX) {
        uint16_t v = cbr >= NO_CBR ? (uint16_t)(NO_CBR - 1u) : (uint16_t)cbr;
        s->cbr_avg_ppm = s->cbr_avg_ppm == NO_CBR ? v : (uint16_t)((int32_t)s->cbr_avg_ppm + ((int32_t)v - s->cbr_avg_ppm) / 4);
    }
}

static void open_cur(m17l_lq_t *q, uint32_t now)
{
    memset(&q->cur, 0, sizeof q->cur);
    q->cur.start_ms = q->cur.last_ms = now;
    q->cur.rssi_min = q->cur.rssi_max = q->cur.rssi_last = M17L_LQ_RSSI_NONE;
    q->cur.flags = M17L_LQ_F_OPEN;
    q->have_fn = false;
}

/* a transmission silent for M17L_LQ_GAP_MS ended without an end event */
static void close_stale(m17l_lq_t *q, uint32_t now)
{
    if ((q->cur.flags & M17L_LQ_F_OPEN) && (uint32_t)(now - q->cur.last_ms) > M17L_LQ_GAP_MS)
        close_cur(q, false);
}

void m17l_lq_lsf(m17l_lq_t *q, uint64_t src, uint32_t now)
{
    wbegin(q);
    close_stale(q, now);
    m17l_lq_tx_t *c = &q->cur;
    if ((c->flags & M17L_LQ_F_OPEN) && (c->flags & M17L_LQ_F_SRC) && c->src != src)
        close_cur(q, false);        /* someone else now: a new transmission */
    if (!(c->flags & M17L_LQ_F_OPEN))
        open_cur(q, now);
    if (!(c->flags & M17L_LQ_F_SRC)) {
        c->src = src;
        c->flags |= M17L_LQ_F_SRC;
        if (c->frames != 0)
            c->flags |= M17L_LQ_F_LATE;
    }
    c->last_ms = now;
    m17l_lq_station_t *s = find_or_add(q, src, now);
    s->heard_ms = now ? now : 1u;
    wend(q);
}

void m17l_lq_frame(m17l_lq_t *q, uint16_t fn_raw, int errs, bool lich_bad, int16_t rssi, uint32_t now)
{
    wbegin(q);
    close_stale(q, now);
    m17l_lq_tx_t *c = &q->cur;
    if (!(c->flags & M17L_LQ_F_OPEN))
        open_cur(q, now);           /* frames before any LSF: the source is unknown until one comes */
    c->last_ms = now;
    if (c->flags & M17L_LQ_F_SRC) {
        m17l_lq_station_t *s = find(q, c->src);
        if (s != NULL)
            s->heard_ms = now ? now : 1u;
    }
    if (c->frames == 0xFFFFu || c->rssi_n == 0xFFFFu)
        rescale(c);                 /* 44 minutes of frames: halve, then go on counting */
    c->frames++;
    if (lich_bad)
        sat16(&c->lich_bad, 1);
    if (rssi != M17L_LQ_RSSI_NONE) {
        if (c->rssi_n == 0 || rssi < c->rssi_min)
            c->rssi_min = rssi;
        if (c->rssi_n == 0 || rssi > c->rssi_max)
            c->rssi_max = rssi;
        c->rssi_last = rssi;
        c->rssi_sum += rssi;    /* rssi_n < 65535 here (rescaled above) */
        c->rssi_n++;
    }
    if (errs < 0) {
        sat16(&c->frames_bad, 1);   /* its frame number is not meaningful */
        wend(q);
        return;
    }
    sat32(&c->bits_corrected, (uint32_t)errs);
    uint16_t fn = fn_raw & 0x7FFFu;
    if (q->have_fn) {
        uint16_t d = (uint16_t)((fn - q->last_fn) & 0x7FFFu);
        if (d >= 2u && d < 0x100u)
            sat16(&c->fn_missing, d - 1u);  /* a larger jump is a resynchronization, not a count of lost frames */
    }
    q->last_fn = fn;
    q->have_fn = true;
    if (fn_raw & 0x8000u)
        close_cur(q, true);
    wend(q);
}

void m17l_lq_packet(m17l_lq_t *q, uint64_t src, int16_t rssi, uint32_t now)
{
    wbegin(q);
    close_stale(q, now);
    sat32(&q->packets, 1);
    m17l_lq_tx_t *c = &q->cur;
    if ((c->flags & M17L_LQ_F_OPEN) && (c->flags & M17L_LQ_F_SRC) && c->src == src) {
        c->flags |= M17L_LQ_F_PACKET;
        c->last_ms = now;
        if (rssi != M17L_LQ_RSSI_NONE && c->rssi_n == 0xFFFFu)
            rescale(c);
        if (rssi != M17L_LQ_RSSI_NONE) {
            if (c->rssi_n == 0 || rssi < c->rssi_min)
                c->rssi_min = rssi;
            if (c->rssi_n == 0 || rssi > c->rssi_max)
                c->rssi_max = rssi;
            c->rssi_last = rssi;
            c->rssi_sum += rssi;
            c->rssi_n++;
        }
    }
    m17l_lq_station_t *s = find_or_add(q, src, now);
    s->heard_ms = now ? now : 1u;
    sat16(&s->packets, 1);
    wend(q);
}

void m17l_lq_end(m17l_lq_t *q, uint32_t now)
{
    (void)now;
    wbegin(q);
    close_cur(q, false);
    wend(q);
}

/* ---- readers ---- */
static bool snap(const m17l_lq_t *q, void *out, const void *src, size_t n)
{
    for (int tries = 0; tries < 16; tries++) {
        uint32_t s1 = q->seq;
        BARRIER();
        memcpy(out, src, n);
        BARRIER();
        if ((s1 & 1u) == 0 && q->seq == s1)
            return true;
    }
    return false;   /* the writer kept changing it (not seen in practice: it writes once per 40 ms frame) */
}

bool m17l_lq_current(const m17l_lq_t *q, m17l_lq_tx_t *out)
{
    return snap(q, out, &q->cur, sizeof *out) && out->start_ms != 0;
}

/* a station with the current transmission folded in while it is open */
static bool station_copy(const m17l_lq_t *q, unsigned k, m17l_lq_station_t *out)
{
    for (int tries = 0; tries < 16; tries++) {
        uint32_t s1 = q->seq;
        BARRIER();
        memcpy(out, &q->st[k], sizeof *out);
        bool merge = (q->cur.flags & M17L_LQ_F_OPEN) && (q->cur.flags & M17L_LQ_F_SRC) && q->cur.src == out->last.src;
        if (merge)
            memcpy(&out->last, &q->cur, sizeof out->last);
        BARRIER();
        if ((s1 & 1u) == 0 && q->seq == s1)
            return out->heard_ms != 0;
    }
    return false;
}

bool m17l_lq_heard(const m17l_lq_t *q, unsigned i, m17l_lq_station_t *out)
{
    uint8_t order[M17L_LQ_STATIONS];
    uint32_t heard[M17L_LQ_STATIONS];
    unsigned n = 0;

    for (unsigned k = 0; k < M17L_LQ_STATIONS; k++) {
        uint32_t h = q->st[k].heard_ms;     /* one aligned word: a torn order costs nothing, the copy is checked */
        if (h == 0)
            continue;
        unsigned at = n++;
        while (at > 0 && (int32_t)(h - heard[at - 1]) > 0) {
            heard[at] = heard[at - 1];
            order[at] = order[at - 1];
            at--;
        }
        heard[at] = h;
        order[at] = (uint8_t)k;
    }
    return i < n && station_copy(q, order[i], out);
}

bool m17l_lq_station(const m17l_lq_t *q, uint64_t src, m17l_lq_station_t *out)
{
    for (unsigned k = 0; k < M17L_LQ_STATIONS; k++)
        if (q->st[k].heard_ms != 0 && q->st[k].last.src == src)
            return station_copy(q, k, out) && out->last.src == src;
    return false;
}

bool m17l_lq_active(const m17l_lq_tx_t *t, uint32_t now)
{
    return (t->flags & M17L_LQ_F_OPEN) && (uint32_t)(now - t->last_ms) <= M17L_LQ_ACTIVE_MS;
}

bool m17l_lq_covers(const m17l_lq_tx_t *t, uint32_t at_ms)
{
    return t->start_ms != 0 && (int32_t)(at_ms - t->start_ms) >= 0 && (int32_t)(at_ms - t->last_ms) <= 1000;
}
