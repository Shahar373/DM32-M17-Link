/* SPDX-License-Identifier: MIT */
/* M17Link VD protocol: messages, stream slots, duplicate filter (m17l_vd.h, docs/protocol/M17LINK_VD.md) */
#include "m17l_vd.h"

#include <string.h>

/* A compiler barrier: on the single-core radio it orders the queue's data before its index (and the reverse) */
#if defined(__GNUC__)
#define M17L_BARRIER() __asm__ __volatile__("" ::: "memory")
#else
#define M17L_BARRIER() do { } while (0)
#endif

uint16_t m17l_vd_crc(const uint8_t *data, size_t len)
{
    uint16_t crc = 0xFFFFu;

    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)((uint16_t)data[i] << 8);
        for (unsigned b = 0; b < 8; b++)
            crc = (uint16_t)((crc & 0x8000u) ? ((unsigned)crc << 1) ^ 0x5935u : (unsigned)crc << 1);
    }
    return crc;
}

static void put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static void put32(uint8_t *p, uint32_t v) { put16(p, (uint16_t)(v >> 16)); put16(p + 2, (uint16_t)v); }
static uint16_t get16(const uint8_t *p) { return (uint16_t)((p[0] << 8) | p[1]); }
static uint32_t get32(const uint8_t *p) { return ((uint32_t)get16(p) << 16) | get16(p + 2); }

/* Strict UTF-8 (no NUL, no overlong forms, no surrogates) */
static bool utf8_ok(const uint8_t *s, size_t n);

bool m17l_utf8_ok(const uint8_t *s, size_t n)
{
    return utf8_ok(s, n);
}

static bool utf8_ok(const uint8_t *s, size_t n)
{
    size_t i = 0;

    while (i < n) {
        uint8_t c = s[i++];
        unsigned tail;
        uint32_t cp;

        if (c == 0)
            return false;
        if (c < 0x80u)
            continue;
        if (c >= 0xC2u && c <= 0xDFu)
            tail = 1, cp = c & 0x1Fu;
        else if (c >= 0xE0u && c <= 0xEFu)
            tail = 2, cp = c & 0x0Fu;
        else if (c >= 0xF0u && c <= 0xF4u)
            tail = 3, cp = c & 0x07u;
        else
            return false;
        if (tail > n - i)
            return false;
        for (unsigned k = 0; k < tail; k++) {
            uint8_t b = s[i++];
            if ((b & 0xC0u) != 0x80u)
                return false;
            cp = (cp << 6) | (b & 0x3Fu);
        }
        if ((tail == 2 && cp < 0x800u) || (tail == 3 && cp < 0x10000u) || (cp >= 0xD800u && cp <= 0xDFFFu) ||
            cp > 0x10FFFFu)
            return false;
    }
    return true;
}

static bool body_ok(uint8_t type, const uint8_t *b, uint8_t n)
{
    switch (type) {
    case M17L_VD_TEXT:
        return n >= 1 && n <= M17L_VD_TEXT_MAX && utf8_ok(b, n);
    case M17L_VD_LOCATION: {
#if M17L_VD_LOC_V2
        /* format B: source 0-4 or 7 (unknown is only for v1 bodies, never sent), dimension 0-2, bits 5-7 zero */
        if (n == M17L_VD_LOC_V2_LEN && (M17L_VD_LOC_SRC(b[15]) > M17L_VD_LOC_SRC_HOST || M17L_VD_LOC_DIM(b[15]) > 2u ||
                                         (b[15] & 0xE0u) != 0))
            return false;
        if (n != M17L_VD_LOC_V1_LEN && n != M17L_VD_LOC_V2_LEN)
            return false;
#else
        if (n != M17L_VD_LOC_V1_LEN)
            return false;
#endif
        int32_t lat = (int32_t)get32(b), lon = (int32_t)get32(b + 4);
        return lat >= -900000000 && lat <= 900000000 && lon >= -1800000000 && lon <= 1800000000;
    }
    case M17L_VD_BATTERY:
        return n == 4 && (b[2] <= 100 || b[2] == 255) && b[3] <= 1;
    case M17L_VD_STATUS:
        return n >= 1 && n <= 1 + M17L_VD_TEXT_MAX && (n == 1 || utf8_ok(b + 1, (size_t)n - 1));
    case M17L_VD_TELEMETRY:
        return n >= 5 && n % 5 == 0;
    case M17L_VD_ACK:
        return n == 3 && b[2] <= M17L_VD_ACK_REJECT;
    case M17L_VD_LINKTEST:
        return n >= 9;
    case M17L_VD_ECHO:
        return n == 12;
    default:
        return false;
    }
}

size_t m17l_vd_encode(const m17l_vd_msg_t *m, uint8_t out[M17L_VD_MSG_MAX])
{
    size_t n = 0;

    if (m == NULL || m->type == 0 || m->type > M17L_VD_TYPE_MAX || (m->flags & ~M17L_VD_F_KNOWN) != 0 ||
        m->len > M17L_VD_BODY_MAX || !body_ok(m->type, m->body, m->len))
        return 0;
    if ((m->flags & M17L_VD_F_DST) && (m->dst == 0 || m->dst > 0xFFFFFFFFFFFFull))
        return 0;
    out[n++] = M17L_VD_MAGIC;
    out[n++] = m->type;
    out[n++] = m->flags;
    put16(out + n, m->id);
    n += 2;
    if (m->flags & M17L_VD_F_DST) {
        for (int i = 5; i >= 0; i--)
            out[n++] = (uint8_t)(m->dst >> (8 * i));
    }
    out[n++] = m->len;
    memcpy(out + n, m->body, m->len);
    n += m->len;
    put16(out + n, m17l_vd_crc(out, n));
    return n + 2;
}

int m17l_vd_peek_len(const uint8_t *in, size_t have)
{
    if (have >= 1 && in[0] != M17L_VD_MAGIC)
        return M17L_VD_E_MAGIC;
    if (have < 3)
        return 0;
    if ((in[2] & ~M17L_VD_F_KNOWN) != 0)
        return M17L_VD_E_FLAGS;
    size_t at = (in[2] & M17L_VD_F_DST) ? 11u : 5u;   /* where len is */
    if (have <= at)
        return 0;
    if (in[at] > M17L_VD_BODY_MAX)
        return M17L_VD_E_LEN;
    return (int)(at + 1 + in[at] + 2);
}

int m17l_vd_decode(const uint8_t *in, size_t len, m17l_vd_msg_t *m)
{
    int total = m17l_vd_peek_len(in, len);

    if (total < 0)
        return total;
    if (total == 0 || (size_t)total > len)
        return M17L_VD_E_SHORT;
    if (get16(in + total - 2) != m17l_vd_crc(in, (size_t)total - 2))
        return M17L_VD_E_CRC;
    if (in[1] == 0 || in[1] > M17L_VD_TYPE_MAX)
        return M17L_VD_E_TYPE;
    memset(m, 0, sizeof *m);
    m->type = in[1];
    m->flags = in[2];
    m->id = get16(in + 3);
    size_t at = 5;
    if (m->flags & M17L_VD_F_DST) {
        for (int i = 0; i < 6; i++)
            m->dst = (m->dst << 8) | in[at++];
        if (m->dst == 0)
            return M17L_VD_E_BODY;
    }
    m->len = in[at++];
    memcpy(m->body, in + at, m->len);
    if (!body_ok(m->type, m->body, m->len))
        return M17L_VD_E_BODY;
    return total;
}

bool m17l_vd_set_text(m17l_vd_msg_t *m, const char *utf8)
{
    size_t n = utf8 != NULL ? strlen(utf8) : 0;

    if (n == 0 || n > M17L_VD_TEXT_MAX || !utf8_ok((const uint8_t *)utf8, n))
        return false;
    m->type = M17L_VD_TEXT;
    m->len = (uint8_t)n;
    memcpy(m->body, utf8, n);
    return true;
}

bool m17l_vd_set_location(m17l_vd_msg_t *m, const m17l_vd_location_t *l)
{
    uint8_t b[11];

    put32(b, (uint32_t)l->lat_e7);
    put32(b + 4, (uint32_t)l->lon_e7);
    put16(b + 8, (uint16_t)l->alt_m);
    b[10] = l->flags;
    if (!body_ok(M17L_VD_LOCATION, b, 11))
        return false;
    m->type = M17L_VD_LOCATION;
    m->len = 11;
    memcpy(m->body, b, 11);
    return true;
}

bool m17l_vd_get_location(const m17l_vd_msg_t *m, m17l_vd_location_t *l)
{
    if (m->type != M17L_VD_LOCATION || (m->len != M17L_VD_LOC_V1_LEN && !(M17L_VD_LOC_V2 && m->len == M17L_VD_LOC_V2_LEN)))
        return false;
    l->lat_e7 = (int32_t)get32(m->body);
    l->lon_e7 = (int32_t)get32(m->body + 4);
    l->alt_m = (int16_t)get16(m->body + 8);
    l->flags = m->body[10];
    return true;
}

#if M17L_VD_LOC_V2
bool m17l_vd_set_location2(m17l_vd_msg_t *m, const m17l_vd_location2_t *l)
{
    uint8_t b[M17L_VD_LOC_V2_LEN];

    put32(b, (uint32_t)l->loc.lat_e7);
    put32(b + 4, (uint32_t)l->loc.lon_e7);
    put16(b + 8, (uint16_t)l->loc.alt_m);
    b[10] = l->loc.flags;
    put32(b + 11, l->fix_time);
    b[15] = l->src_q;
    if (!body_ok(M17L_VD_LOCATION, b, sizeof b))
        return false;
    m->type = M17L_VD_LOCATION;
    m->len = (uint8_t)sizeof b;
    memcpy(m->body, b, sizeof b);
    return true;
}

bool m17l_vd_get_location2(const m17l_vd_msg_t *m, m17l_vd_location2_t *l)
{
    if (!m17l_vd_get_location(m, &l->loc))
        return false;
    if (m->len == M17L_VD_LOC_V2_LEN) {
        l->fix_time = get32(m->body + 11);
        l->src_q = m->body[15];
    } else {
        l->fix_time = 0;
        l->src_q = M17L_VD_LOC_SRC_UNKNOWN;
    }
    return true;
}
#endif

size_t m17l_vd_coord_text(char *out, size_t cap, int32_t e7)
{
    char tmp[M17L_VD_COORD_TEXT];
    size_t n = 0;
    uint32_t a = e7 < 0 ? (uint32_t)0 - (uint32_t)e7 : (uint32_t)e7;  /* also INT32_MIN, without overflow */
    uint32_t whole = a / 10000000u, frac = (a % 10000000u) / 1000u;
    char digits[10];
    unsigned nd = 0;

    if (out == NULL || cap < M17L_VD_COORD_TEXT)
        return 0;
    if (e7 < 0)
        tmp[n++] = '-';
    do {
        digits[nd++] = (char)('0' + whole % 10u);
        whole /= 10u;
    } while (whole != 0 && nd < sizeof digits);
    while (nd > 0)
        tmp[n++] = digits[--nd];
    tmp[n++] = '.';
    for (uint32_t d = 1000u; d > 0; d /= 10u)
        tmp[n++] = (char)('0' + (frac / d) % 10u);
    tmp[n] = '\0';
    memcpy(out, tmp, n + 1);
    return n;
}

bool m17l_vd_set_battery(m17l_vd_msg_t *m, const m17l_vd_battery_t *bat)
{
    uint8_t b[4];

    put16(b, bat->mv);
    b[2] = bat->percent;
    b[3] = bat->charging ? 1 : 0;
    if (!body_ok(M17L_VD_BATTERY, b, 4))
        return false;
    m->type = M17L_VD_BATTERY;
    m->len = 4;
    memcpy(m->body, b, 4);
    return true;
}

bool m17l_vd_get_battery(const m17l_vd_msg_t *m, m17l_vd_battery_t *bat)
{
    if (m->type != M17L_VD_BATTERY || m->len != 4)
        return false;
    bat->mv = get16(m->body);
    bat->percent = m->body[2];
    bat->charging = m->body[3];
    return true;
}

bool m17l_vd_set_status(m17l_vd_msg_t *m, uint8_t code, const char *text)
{
    size_t n = text != NULL ? strlen(text) : 0;

    if (code == 0 || n > M17L_VD_TEXT_MAX || (n > 0 && !utf8_ok((const uint8_t *)text, n)))
        return false;
    m->type = M17L_VD_STATUS;
    m->body[0] = code;
    if (n > 0)  /* a status with no text passes NULL: memcpy's source must never be NULL, even for 0 bytes */
        memcpy(m->body + 1, text, n);
    m->len = (uint8_t)(n + 1);
    return true;
}

bool m17l_vd_set_telemetry(m17l_vd_msg_t *m, const uint8_t *channels, const int32_t *values, unsigned n)
{
    if (n == 0 || n * 5u > M17L_VD_BODY_MAX - 6u)
        return false;
    for (unsigned i = 0; i < n; i++) {
        m->body[5 * i] = channels[i];
        put32(m->body + 5 * i + 1, (uint32_t)values[i]);
    }
    m->type = M17L_VD_TELEMETRY;
    m->len = (uint8_t)(5 * n);
    return true;
}

bool m17l_vd_set_ack(m17l_vd_msg_t *m, uint16_t acked, uint8_t result)
{
    if (result > M17L_VD_ACK_REJECT)
        return false;
    m->type = M17L_VD_ACK;
    put16(m->body, acked);
    m->body[2] = result;
    m->len = 3;
    m->flags &= (uint8_t)~M17L_VD_F_ACKREQ;     /* an ACK is never acknowledged */
    return true;
}

bool m17l_vd_get_ack(const m17l_vd_msg_t *m, uint16_t *acked, uint8_t *result)
{
    if (m->type != M17L_VD_ACK || m->len != 3)
        return false;
    *acked = get16(m->body);
    *result = m->body[2];
    return true;
}

bool m17l_vd_get_text(const m17l_vd_msg_t *m, char *out, size_t cap)
{
    const uint8_t *s;
    size_t n;

    if (m->type == M17L_VD_TEXT)
        s = m->body, n = m->len;
    else if (m->type == M17L_VD_STATUS && m->len >= 1)
        s = m->body + 1, n = (size_t)m->len - 1;
    else
        return false;
    if (cap == 0 || n >= cap || !utf8_ok(s, n))
        return false;
    memcpy(out, s, n);
    out[n] = '\0';
    return true;
}

/* ---- TX ---------------------------------------------------------------------------------------------------------- */
void m17l_vd_tx_init(m17l_vd_tx_t *t)
{
    memset(t, 0, sizeof *t);
}

unsigned m17l_vd_tx_queued(const m17l_vd_tx_t *t)
{
    return (uint8_t)(t->head - (t->cut_set ? t->cut : t->tail));
}

void m17l_vd_tx_withdraw(m17l_vd_tx_t *t)
{
    t->cut = t->head;
    M17L_BARRIER();
    t->cut_set = 1;
}

bool m17l_vd_tx_push(m17l_vd_tx_t *t, const uint8_t *enc, size_t len, uint8_t repeats)
{
    uint8_t h = t->head;
    m17l_vd_msg_t check;

    if (enc == NULL || len == 0 || len > M17L_VD_MSG_MAX || repeats == 0 || repeats > 3 ||
        m17l_vd_decode(enc, len, &check) != (int)len || m17l_vd_tx_queued(t) >= M17L_VD_TXQ) {
        t->refused++;
        return false;
    }
    memcpy(t->buf[h % M17L_VD_TXQ], enc, len);
    t->len[h % M17L_VD_TXQ] = (uint8_t)len;
    t->repeats[h % M17L_VD_TXQ] = repeats;
    M17L_BARRIER();
    t->head = (uint8_t)(h + 1);
    return true;
}

bool m17l_vd_tx_slot(m17l_vd_tx_t *t, uint8_t out[M17L_VD_SLOT])
{
    if (t->cut_set) {                   /* withdrawn: also the message under way, whose receiver drops it as cut */
        t->tail = t->cut;
        t->off = 0;
        t->sent_copies = 0;
        t->cut_set = 0;
    }
    uint8_t tl = t->tail;

    memset(out, 0, M17L_VD_SLOT);
    if (tl == t->head) {
        t->slots_idle++;
        return false;
    }
    M17L_BARRIER();
    const uint8_t *msg = t->buf[tl % M17L_VD_TXQ];
    uint8_t len = t->len[tl % M17L_VD_TXQ];
    uint8_t n = (uint8_t)(len - t->off) > M17L_VD_SLOT_DATA ? M17L_VD_SLOT_DATA : (uint8_t)(len - t->off);

    if (t->off == 0)
        t->seq = 0;
    out[0] = (uint8_t)(0x80u | (t->off == 0 ? 0x40u : 0) | ((n - 1u) << 3) | (t->seq & 7u));
    memcpy(out + 1, msg + t->off, n);
    t->off = (uint8_t)(t->off + n);
    t->seq++;
    t->slots_data++;
    if (t->off >= len) {
        t->off = 0;
        if (++t->sent_copies >= t->repeats[tl % M17L_VD_TXQ]) {
            t->sent_copies = 0;
            t->msgs_sent++;
            M17L_BARRIER();
            t->tail = (uint8_t)(tl + 1);
        }
    }
    return true;
}

void m17l_vd_tx_restart(m17l_vd_tx_t *t)
{
    if (t->off != 0)
        t->restarts++;
    t->off = 0;
}

/* ---- RX ---------------------------------------------------------------------------------------------------------- */
void m17l_vd_rx_init(m17l_vd_rx_t *r)
{
    memset(r, 0, sizeof *r);
}

static bool seen_before(m17l_vd_rx_t *r, uint64_t src, uint16_t id, uint8_t type, uint16_t crc, uint32_t now)
{
#if M17L_RELIABLE
    /* Only what a person reads is filtered (texts and statuses). Reports, receipts and tests are repeatable: they must
     * not push a text out of this small table (a station reporting every 15 s would do so in four minutes). The key
     * is the sender, the id and the message's CRC, so a restarted sender that reuses id 1 for a different text is new,
     * while a retry (the same bytes) is a repeat */
    if (type != M17L_VD_TEXT && type != M17L_VD_STATUS)
        return false;
#else
    (void)crc;
#endif
    for (unsigned i = 0; i < M17L_VD_DEDUP; i++) {
        m17l_vd_seen_t *s = &r->seen[i];
        if (s->src == src && s->id == id && s->type == type && s->src != 0 && (uint32_t)(now - s->at_ms) < M17L_VD_DEDUP_MS
#if M17L_RELIABLE
            && s->crc == crc
#endif
            ) {
            s->at_ms = now;
            return true;
        }
    }
#if M17L_RELIABLE
    r->seen[r->seen_next] = (m17l_vd_seen_t){ src, id, type, crc, now };
#else
    r->seen[r->seen_next] = (m17l_vd_seen_t){ src, id, type, now };
#endif
    r->seen_next = (uint8_t)((r->seen_next + 1u) % M17L_VD_DEDUP);
    return false;
}

m17l_vd_rx_result_t m17l_vd_rx_message(m17l_vd_rx_t *r, uint64_t src, const uint8_t *in, size_t len, uint32_t now_ms,
                                       m17l_vd_msg_t *m)
{
    int n = m17l_vd_decode(in, len, m);

    if (n == M17L_VD_E_CRC) {
        r->crc_fail++;
        return M17L_VD_RX_NONE;
    }
    if (n <= 0 || (size_t)n != len) {
        r->bad_header++;
        return M17L_VD_RX_NONE;
    }
    /* an anonymous source (0) is never filtered: it cannot be told apart */
    if (src != 0 && seen_before(r, src, m->id, m->type, (uint16_t)(((uint16_t)in[len - 2] << 8) | in[len - 1]), now_ms)) {
        r->dups++;
        return M17L_VD_RX_DUP;
    }
    r->msgs++;
    return M17L_VD_RX_NEW;
}

void m17l_vd_rx_end(m17l_vd_rx_t *r)
{
    r->active = false;
    r->have = 0;
}

m17l_vd_rx_result_t m17l_vd_rx_slot(m17l_vd_rx_t *r, uint64_t src, const uint8_t slot[M17L_VD_SLOT], bool lost,
                                    uint32_t now_ms, m17l_vd_msg_t *m)
{
    r->slots++;
    if (lost) {
        if (r->active)
            r->lost_breaks++;
        m17l_vd_rx_end(r);
        return M17L_VD_RX_NONE;
    }
    uint8_t ctl = slot[0];
    if ((ctl & 0x80u) == 0) {           /* idle (or a corrupted control byte: the next slot's sequence tells) */
        r->idle++;
        return M17L_VD_RX_NONE;
    }
    uint8_t n = (uint8_t)(((ctl >> 3) & 7u) + 1u), seq = ctl & 7u;
    if (n > M17L_VD_SLOT_DATA) {
        r->bad_header++;
        m17l_vd_rx_end(r);
        return M17L_VD_RX_NONE;
    }
    if (ctl & 0x40u) {
        if (r->active)
            r->seq_breaks++;            /* a new message before the last completed */
        r->active = true;
        r->have = 0;
        if (seq != 0) {
            r->bad_header++;
            m17l_vd_rx_end(r);
            return M17L_VD_RX_NONE;
        }
    } else if (!r->active) {
        return M17L_VD_RX_NONE;         /* the middle of a message whose start we missed */
    } else if (seq != r->next_seq) {
        r->seq_breaks++;
        m17l_vd_rx_end(r);
        return M17L_VD_RX_NONE;
    }
    if ((size_t)r->have + n > M17L_VD_MSG_MAX) {
        r->bad_header++;
        m17l_vd_rx_end(r);
        return M17L_VD_RX_NONE;
    }
    memcpy(r->buf + r->have, slot + 1, n);
    r->have = (uint8_t)(r->have + n);
    r->next_seq = (uint8_t)((seq + 1u) & 7u);
    int total = m17l_vd_peek_len(r->buf, r->have);
    if (total < 0 || (total > 0 && r->have > total)) {
        r->bad_header++;
        m17l_vd_rx_end(r);
        return M17L_VD_RX_NONE;
    }
    if (total == 0 || r->have < total)
        return M17L_VD_RX_NONE;
    uint8_t have = r->have;
    m17l_vd_rx_end(r);
    return m17l_vd_rx_message(r, src, r->buf, have, now_ms, m);
}
