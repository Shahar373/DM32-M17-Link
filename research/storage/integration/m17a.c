/* SPDX-License-Identifier: MIT */
/* m17a: the proposed application storage contract m17a@1.1 (research, Phase 18B.3). See m17a.h. HOST only. */
#include "m17a.h"

#include <string.h>

static void w32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

static uint32_t r32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static bool time_ok(m17a_time_t t)
{
    return (t.value == M17M_TIME_UNKNOWN) == (t.quality == M17M_TQ_UNKNOWN) && t.quality <= M17M_TQ_MANUAL;
}

/* ---- stamp: written with the first change, never by open ---- */
static int stamp(m17a_t *a)
{
    if (a->rdonly) {
        return M17S_ERR_RDONLY;
    }
    if (a->stamped) {
        return M17S_OK;
    }
    uint8_t b[2] = { M17A_VER_MAJOR, M17A_VER_MINOR };
    int r = m17s_put(a->s, M17M_T_META, M17A_META_STAMP, 1, b, 2);
    if (r == M17S_OK) {
        a->stamped = true;
    }
    return r;
}

typedef struct {
    uint32_t max;
} maxc_t;

static int max_cb(void *ctx, const m17s_info_t *in)
{
    maxc_t *c = (maxc_t *)ctx;
    if (in->id > c->max) {
        c->max = in->id;
    }
    return 0;
}

static uint32_t meta_u32(m17s_t *s, uint32_t id)
{
    uint8_t b[4];
    uint16_t len = 0;
    return m17s_get(s, M17M_T_META, id, b, sizeof(b), &len, NULL) == M17S_OK && len == 4 ? r32(b) : 0;
}

int m17a_open(m17a_t *a, m17s_t *s)
{
    memset(a, 0, sizeof(*a));
    a->s = s;
    int r = m17m_open(&a->m, s);
    if (r != M17S_OK) {
        return r;
    }
    uint8_t b[2];
    uint16_t len = 0;
    if (m17s_get(s, M17M_T_META, M17A_META_STAMP, b, sizeof(b), &len, NULL) == M17S_OK && len == 2) {
        a->stamped = true;
        if (b[0] > M17A_VER_MAJOR) {
            a->rdonly = true;   /* a newer contract: read what we understand, write nothing */
        }
    }
    if (s->rdonly) {
        a->rdonly = true;
    }
    maxc_t c = { 0 };
    m17s_iter(s, M17M_T_VOICE, max_cb, &c);
    uint32_t floor = meta_u32(s, M17A_META_VOICE_FLOOR);
    uint32_t base = c.max > floor ? c.max : floor;
    a->next_voice = base >= (1u << 24) ? (1u << 24) : base + 1u;   /* saturate (a forged floor never wraps to 0) */
    return M17S_OK;
}

/* ---- decoding a stored message inside an iteration ---- */
static int read_msg(m17a_t *a, const m17s_info_t *in, m17m_msg_t *msg)
{
    uint8_t b[M17M_TEXT_MAX + 64];
    int n = m17s_read(a->s, in, b, sizeof(b));
    if (n < 0) {
        return n;
    }
    msg->id = in->id;
    return m17m_msg_decode(in->ver, b, in->len, msg);
}

typedef struct {
    m17a_t *a;
    uint32_t conv, before, unread, last, count;
    uint32_t *ids;
    int max, n;
    bool unread_only;
} convscan_t;

/* keep the `max` largest ids below `before`, sorted descending */
static void keep_desc(uint32_t *ids, int max, int *n, uint32_t id)
{
    int pos = *n;
    while (pos > 0 && ids[pos - 1] < id) {
        pos--;
    }
    if (pos >= max) {
        return;
    }
    int last = *n < max ? *n : max - 1;
    for (int i = last; i > pos; i--) {
        ids[i] = ids[i - 1];
    }
    ids[pos] = id;
    if (*n < max) {
        (*n)++;
    }
}

static int convscan_cb(void *ctx, const m17s_info_t *in)
{
    convscan_t *c = (convscan_t *)ctx;
    m17m_msg_t msg;
    if (read_msg(c->a, in, &msg) != M17S_OK || msg.conv != c->conv) {
        return 0;
    }
    c->count++;
    if (!(msg.flags & M17M_F_OUT) && (msg.flags & M17M_F_UNREAD)) {
        c->unread++;
        if (c->unread_only && c->ids) {
            keep_desc(c->ids, c->max, &c->n, in->id);
        }
    }
    if (in->id > c->last) {
        c->last = in->id;
    }
    if (!c->unread_only && c->ids && (!c->before || in->id < c->before)) {
        keep_desc(c->ids, c->max, &c->n, in->id);
    }
    return 0;
}

/* ---- conversations ---- */
typedef struct {
    m17a_t *a;
    const char *peer;
    uint32_t found, max;
} peerctx_t;

static int peer_cb(void *ctx, const m17s_info_t *in)
{
    peerctx_t *c = (peerctx_t *)ctx;
    uint8_t b[6 + M17M_CALL_MAX];
    if (in->id > c->max) {
        c->max = in->id;
    }
    if (in->len > sizeof(b) || m17s_read(c->a->s, in, b, sizeof(b)) < 0 || b[0] > M17M_CALL_MAX) {
        return 0;
    }
    if (strlen(c->peer) == b[0] && memcmp(b + 1, c->peer, b[0]) == 0) {
        c->found = in->id;
        return 1;
    }
    return 0;
}

static void upcase(const char *in, char *out)
{
    size_t i = 0;
    for (; in[i] && i < M17M_CALL_MAX; i++) {
        out[i] = (in[i] >= 'a' && in[i] <= 'z') ? (char)(in[i] - 'a' + 'A') : in[i];
    }
    out[i] = 0;
}

int m17a_conv_for_peer(m17a_t *a, const char *peer, bool create, uint32_t *conv)
{
    char p[M17M_CALL_MAX + 1];
    if (!peer || !peer[0] || strlen(peer) > M17M_CALL_MAX) {
        return M17S_ERR_INVAL;
    }
    upcase(peer, p);
    /* Everyone has its fixed id (m17a@1.1); it is found or made there, never under a station id */
    bool everyone = strcmp(p, "ALL") == 0;
    peerctx_t c = { a, p, 0, 0 };
    int r = m17s_iter(a->s, M17M_T_CONV, peer_cb, &c);
    if (r < 0) {
        return r;
    }
    if (c.found) {
        *conv = c.found;
        return M17S_OK;
    }
    if (!create) {
        return M17S_ERR_NOENT;
    }
    if ((r = stamp(a)) != M17S_OK) {
        return r;
    }
    /* a deleted conversation's id is never handed out again (its id may still be remembered by a screen, a reply or
     * a later firmware): new ids start above both the live maximum and the stored floor */
    if (everyone) {
        r = m17m_conv_put(&a->m, M17A_CONV_EVERYONE, p, 0, 0);
        if (r == M17S_OK) {
            *conv = M17A_CONV_EVERYONE;
        }
        return r;
    }
    uint32_t floor = meta_u32(a->s, M17A_META_CONV_FLOOR);
    uint32_t base = c.max > floor ? c.max : floor;
    if (base < M17A_CONV_FIRST - 1u) {
        base = M17A_CONV_FIRST - 1u;    /* ids 1..15 are reserved (m17a@1.1) */
    }
    if (base >= M17A_CONV_ID_LAST) {
        return M17S_ERR_FULL;
    }
    r = m17m_conv_put(&a->m, base + 1u, p, 0, 0);
    if (r == M17S_OK) {
        *conv = base + 1u;
    }
    return r;
}

int m17a_conv_get(m17a_t *a, uint32_t conv, char *peer, uint8_t *flags, uint32_t *unread, uint32_t *last_msg)
{
    uint32_t last_read;
    uint8_t f;
    char p[M17M_CALL_MAX + 1];
    int r = m17m_conv_get(&a->m, conv, p, &last_read, &f);
    if (r != M17S_OK) {
        return r;
    }
    if (f & (uint8_t)~M17A_CF_STORED) {
        a->flags_dropped++;
        f &= M17A_CF_STORED;
    }
    if (peer) {
        strcpy(peer, p);
    }
    if (flags) {
        *flags = f;
    }
    if (unread || last_msg) {
        convscan_t c;
        memset(&c, 0, sizeof(c));
        c.a = a;
        c.conv = conv;
        r = m17s_iter(a->s, M17M_T_MSG, convscan_cb, &c);
        if (r < 0) {
            return r;
        }
        if (unread) {
            *unread = c.unread;
        }
        if (last_msg) {
            *last_msg = c.last;
        }
    }
    return M17S_OK;
}

int m17a_conv_set_flags(m17a_t *a, uint32_t conv, uint8_t set, uint8_t clear)
{
    char p[M17M_CALL_MAX + 1];
    uint32_t last_read;
    uint8_t f;
    if ((set | clear) & (uint8_t)~M17A_CF_STORED) {
        return M17S_ERR_INVAL;
    }
    int r = m17m_conv_get(&a->m, conv, p, &last_read, &f);
    if (r != M17S_OK) {
        return r;
    }
    uint8_t nf = (uint8_t)(((f | set) & (uint8_t)~clear) & M17A_CF_STORED);
    if (nf == f) {
        return M17S_OK;   /* no write for no change (wear) */
    }
    if ((r = stamp(a)) != M17S_OK) {
        return r;
    }
    return m17m_conv_put(&a->m, conv, p, last_read, nf);
}

typedef struct {
    uint32_t ids[64];
    int n;
} idlist_t;

static int ids_cb(void *ctx, const m17s_info_t *in)
{
    idlist_t *c = (idlist_t *)ctx;
    if (c->n < 64) {
        c->ids[c->n++] = in->id;
    }
    return 0;
}

int m17a_conv_list(m17a_t *a, uint32_t *convs, int max)
{
    idlist_t all;
    all.n = 0;
    int r = m17s_iter(a->s, M17M_T_CONV, ids_cb, &all);
    if (r < 0) {
        return r;
    }
    uint32_t key_last[64];
    uint8_t key_fav[64];
    for (int i = 0; i < all.n; i++) {
        uint8_t f = 0;
        uint32_t last = 0;
        if (m17a_conv_get(a, all.ids[i], NULL, &f, NULL, &last) != M17S_OK) {
            f = 0;
            last = 0;
        }
        key_fav[i] = f & M17A_CF_FAVORITE;
        key_last[i] = last ? last : 0;
    }
    /* insertion sort: favorites first, then newest message first, then newest conversation */
    for (int i = 1; i < all.n; i++) {
        for (int j = i; j > 0; j--) {
            bool before = key_fav[j] > key_fav[j - 1] ||
                          (key_fav[j] == key_fav[j - 1] && (key_last[j] > key_last[j - 1] ||
                                                            (key_last[j] == key_last[j - 1] &&
                                                             all.ids[j] > all.ids[j - 1])));
            if (!before) {
                break;
            }
            uint32_t t = all.ids[j];
            all.ids[j] = all.ids[j - 1];
            all.ids[j - 1] = t;
            t = key_last[j];
            key_last[j] = key_last[j - 1];
            key_last[j - 1] = t;
            uint8_t tf = key_fav[j];
            key_fav[j] = key_fav[j - 1];
            key_fav[j - 1] = tf;
        }
    }
    int n = all.n < max ? all.n : max;
    memcpy(convs, all.ids, (size_t)n * sizeof(uint32_t));
    return n;
}

int m17a_conv_msgs(m17a_t *a, uint32_t conv, uint32_t before_id, uint32_t *ids, int max)
{
    convscan_t c;
    memset(&c, 0, sizeof(c));
    c.a = a;
    c.conv = conv;
    c.before = before_id;
    c.ids = ids;
    c.max = max;
    int r = m17s_iter(a->s, M17M_T_MSG, convscan_cb, &c);
    return r < 0 ? r : c.n;
}

int m17a_conv_mark_read(m17a_t *a, uint32_t conv)
{
    for (;;) {
        uint32_t ids[16];
        convscan_t c;
        memset(&c, 0, sizeof(c));
        c.a = a;
        c.conv = conv;
        c.ids = ids;
        c.max = 16;
        c.unread_only = true;
        int r = m17s_iter(a->s, M17M_T_MSG, convscan_cb, &c);
        if (r < 0) {
            return r;
        }
        if (c.n == 0) {
            break;
        }
        if ((r = stamp(a)) != M17S_OK) {
            return r;
        }
        for (int i = 0; i < c.n; i++) {
            r = m17m_msg_set_flags(&a->m, ids[i], 0, M17M_F_UNREAD);
            if (r != M17S_OK) {
                return r;
            }
        }
    }
    char p[M17M_CALL_MAX + 1];
    uint32_t last_read, last = 0;
    uint8_t f;
    int r = m17m_conv_get(&a->m, conv, p, &last_read, &f);
    if (r != M17S_OK) {
        return r;
    }
    convscan_t c;
    memset(&c, 0, sizeof(c));
    c.a = a;
    c.conv = conv;
    m17s_iter(a->s, M17M_T_MSG, convscan_cb, &c);
    last = c.last;
    if (last != last_read) {
        if ((r = stamp(a)) != M17S_OK) {
            return r;
        }
        return m17m_conv_put(&a->m, conv, p, last, f);
    }
    return M17S_OK;
}

static int draft_slot(m17a_t *a, uint32_t conv, bool want_free, uint8_t *slot);

int m17a_conv_del(m17a_t *a, uint32_t conv)
{
    char p[M17M_CALL_MAX + 1];
    uint32_t last_read;
    uint8_t f;
    int r = m17m_conv_get(&a->m, conv, p, &last_read, &f);
    if (r != M17S_OK) {
        return r;
    }
    if ((r = stamp(a)) != M17S_OK) {
        return r;
    }
    for (;;) {
        uint32_t ids[16];
        int n = m17a_conv_msgs(a, conv, 0, ids, 16);
        if (n < 0) {
            return n;
        }
        if (n == 0) {
            break;
        }
        for (int i = 0; i < n; i++) {
            if ((r = m17a_msg_del(a, ids[i])) != M17S_OK) {
                return r;
            }
        }
    }
    uint8_t slot;
    if (draft_slot(a, conv, false, &slot) == M17S_OK) {
        m17m_draft_del(&a->m, slot);
    }
    /* the id floor first, so the id cannot come back once the record is gone */
    if (conv > meta_u32(a->s, M17A_META_CONV_FLOOR)) {
        uint8_t b[4];
        w32(b, conv);
        if ((r = m17s_put(a->s, M17M_T_META, M17A_META_CONV_FLOOR, 1, b, 4)) != M17S_OK) {
            return r;
        }
    }
    /* the conversation record goes last: a cut before this leaves an empty conversation, never orphan messages that
     * belong to nobody (they would still be listed under their conversation id) */
    return m17s_del(a->s, M17M_T_CONV, conv);
}

/* ---- messages ---- */
/* Out of line: its 256-byte buffer is not on the stack while m17m_msg_add runs (Phase 18B stack work) */
static M17S_NOINLINE int put_raw(m17a_t *a, uint32_t id, uint8_t enc, const uint8_t *raw, uint16_t len)
{
    uint8_t b[1 + M17A_RAW_MAX];
    b[0] = enc;
    if (len) {
        memcpy(b + 1, raw, len);
    }
    return m17s_put(a->s, M17A_T_RAW, id, 1, b, (uint16_t)(1u + len));
}

int m17a_msg_rx(m17a_t *a, const char *peer, const uint8_t *raw, uint16_t len, uint8_t enc, m17a_time_t t,
                uint32_t *id)
{
    if (!time_ok(t) || enc > M17A_ENC_M17_SMS || len > M17A_RAW_MAX || (len && !raw)) {
        return M17S_ERR_INVAL;
    }
    uint32_t conv;
    int r = stamp(a);
    if (r != M17S_OK) {
        return r;
    }
    r = m17a_conv_for_peer(a, peer, true, &conv);
    if (r != M17S_OK) {
        return r;
    }
    m17m_msg_t msg;
    memset(&msg, 0, sizeof(msg));
    upcase(peer, msg.peer);
    uint8_t f = 0;
    if (enc == M17A_ENC_UTF8 || enc == M17A_ENC_M17_SMS) {
        msg.text_len = (uint16_t)m17m_utf8_sanitize(raw, len, msg.text, sizeof(msg.text), &f);
    } else {
        /* not UTF-8: show only the ASCII part, keep every original byte (S5) */
        uint16_t o = 0;
        for (uint16_t i = 0; i < len && o < M17M_TEXT_MAX - 3u; i++) {
            if (raw[i] >= 0x20u && raw[i] < 0x7Fu) {
                msg.text[o++] = (char)raw[i];
            } else {
                msg.text[o++] = (char)0xEF;
                msg.text[o++] = (char)0xBF;
                msg.text[o++] = (char)0xBD;
                f |= M17M_F_SANITIZED;
            }
        }
        msg.text[o] = 0;
        msg.text_len = o;
    }
    msg.flags = (uint8_t)(M17M_F_UNREAD | f);
    msg.state = M17M_ST_NONE;
    msg.time = t.value;
    msg.time_q = t.quality;
    msg.conv = conv;
    /* The original bytes are written first, under the id the message will get (m17m hands out next_id), so a power
     * cut leaves either nothing, or an original without its message (removed by m17a_recover, and replaced or removed
     * here before an id is ever used again), never a message whose original was lost. */
    uint32_t want = a->m.next_id;
    if (want > M17M_ID_LAST) {
        return M17S_ERR_FULL;   /* id space exhausted (m17s_model.h): nothing is written */
    }
    bool differs = enc != M17A_ENC_UTF8 || msg.text_len != len || memcmp(msg.text, raw, len) != 0;
    if (differs) {
        r = put_raw(a, want, enc, raw, len);
    } else {
        r = m17s_del(a->s, M17A_T_RAW, want);   /* a stale original left by a cut */
        r = r == M17S_ERR_NOENT ? M17S_OK : r;
    }
    if (r != M17S_OK) {
        return r;
    }
    r = m17m_msg_add(&a->m, &msg);
    if (r != M17S_OK || msg.id != want) {
        if (differs) {
            m17s_del(a->s, M17A_T_RAW, want);
        }
        return r != M17S_OK ? r : M17S_ERR_CORRUPT;
    }
    *id = msg.id;
    return M17S_OK;
}

int m17a_msg_tx(m17a_t *a, const char *peer, const char *utf8, m17a_time_t t, uint32_t *id)
{
    size_t n = utf8 ? strlen(utf8) : 0;
    if (!time_ok(t) || n == 0 || n > M17M_TEXT_MAX || !m17m_utf8_valid(utf8, (uint32_t)n)) {
        return M17S_ERR_INVAL;
    }
    uint32_t conv;
    int r = stamp(a);
    if (r != M17S_OK) {
        return r;
    }
    r = m17a_conv_for_peer(a, peer, true, &conv);
    if (r != M17S_OK) {
        return r;
    }
    m17m_msg_t msg;
    memset(&msg, 0, sizeof(msg));
    upcase(peer, msg.peer);
    memcpy(msg.text, utf8, n);
    msg.text_len = (uint16_t)n;
    msg.flags = M17M_F_OUT;
    msg.state = M17M_ST_PENDING;
    msg.time = t.value;
    msg.time_q = t.quality;
    msg.conv = conv;
    if (a->m.next_id > M17M_ID_LAST) {
        return M17S_ERR_FULL;
    }
    r = m17s_del(a->s, M17A_T_RAW, a->m.next_id);   /* a stale original left by a cut must not attach to this id */
    if (r != M17S_OK && r != M17S_ERR_NOENT) {
        return r;
    }
    r = m17m_msg_add(&a->m, &msg);
    if (r == M17S_OK) {
        *id = msg.id;
    }
    return r;
}

int m17a_msg_get(m17a_t *a, uint32_t id, m17m_msg_t *out)
{
    return m17m_msg_get(&a->m, id, out);
}

int m17a_msg_raw(m17a_t *a, uint32_t id, uint8_t *enc, uint8_t *buf, uint16_t cap, uint16_t *len)
{
    uint8_t b[1 + M17A_RAW_MAX];
    uint16_t n;
    int r = m17s_get(a->s, M17A_T_RAW, id, b, sizeof(b), &n, NULL);
    if (r == M17S_ERR_NOENT) {
        /* no RAW record: the stored UTF-8 is the original */
        m17m_msg_t msg;
        r = m17m_msg_get(&a->m, id, &msg);
        if (r != M17S_OK) {
            return r;
        }
        if (msg.text_len > cap) {
            return M17S_ERR_TOOBIG;
        }
        memcpy(buf, msg.text, msg.text_len);
        *len = msg.text_len;
        *enc = M17A_ENC_UTF8;
        return M17S_OK;
    }
    if (r != M17S_OK) {
        return r;
    }
    if (n < 1u || b[0] > M17A_ENC_M17_SMS) {
        return M17S_ERR_CORRUPT;
    }
    if (n - 1u > cap) {
        return M17S_ERR_TOOBIG;
    }
    *enc = b[0];
    memcpy(buf, b + 1, n - 1u);
    *len = (uint16_t)(n - 1u);
    return M17S_OK;
}

int m17a_msg_state(m17a_t *a, uint32_t id, uint8_t state)
{
    /* PENDING may only be set on a message of this session: a HELD message becomes PENDING again only through a new
     * outgoing message (the user's new action), never by changing the old one (S3) */
    if (state == M17M_ST_PENDING || state == M17M_ST_HELD || state == M17M_ST_NONE) {
        return M17S_ERR_INVAL;
    }
    int r = stamp(a);
    return r != M17S_OK ? r : m17m_msg_set_state(&a->m, id, state);
}

int m17a_msg_favorite(m17a_t *a, uint32_t id, bool on)
{
    int r = stamp(a);
    if (r != M17S_OK) {
        return r;
    }
    return m17m_msg_set_flags(&a->m, id, on ? M17M_F_FAVORITE : 0, on ? 0 : M17M_F_FAVORITE);
}

int m17a_msg_mark_unread(m17a_t *a, uint32_t id)
{
    m17m_msg_t msg;
    int r = m17m_msg_get(&a->m, id, &msg);
    if (r != M17S_OK) {
        return r;
    }
    if (msg.flags & M17M_F_OUT) {
        return M17S_ERR_INVAL;
    }
    if ((r = stamp(a)) != M17S_OK) {
        return r;
    }
    return m17m_msg_set_flags(&a->m, id, M17M_F_UNREAD, 0);
}

int m17a_msg_del(m17a_t *a, uint32_t id)
{
    int r = stamp(a);
    if (r != M17S_OK) {
        return r;
    }
    /* The message goes first, its original bytes second: a cut between leaves an original without its message, which
     * m17a_recover removes (and m17a_msg_rx/tx remove before the id could be used again). The other order would leave
     * a message whose original was lost, which rule S5 forbids. */
    r = m17m_msg_del(&a->m, id);
    if (r != M17S_OK) {
        return r;
    }
    r = m17s_del(a->s, M17A_T_RAW, id);
    return r == M17S_ERR_NOENT ? M17S_OK : r;
}

/* ---- drafts ---- */
typedef struct {
    m17a_t *a;
    const char *peer;
    uint8_t found, used_mask;
} draftctx_t;

static int draft_cb(void *ctx, const m17s_info_t *in)
{
    draftctx_t *c = (draftctx_t *)ctx;
    uint8_t b[2 + M17M_CALL_MAX + M17M_TEXT_MAX];
    if (in->id < 1u || in->id > M17M_DRAFTS) {
        return 0;
    }
    c->used_mask |= (uint8_t)(1u << (in->id - 1u));
    if (m17s_read(c->a->s, in, b, sizeof(b)) < 0 || b[0] > M17M_CALL_MAX) {
        return 0;
    }
    if (strlen(c->peer) == b[0] && memcmp(b + 1, c->peer, b[0]) == 0 && !c->found) {
        c->found = (uint8_t)in->id;
    }
    return 0;
}

static int draft_slot(m17a_t *a, uint32_t conv, bool want_free, uint8_t *slot)
{
    char p[M17M_CALL_MAX + 1];
    uint32_t last_read;
    uint8_t f;
    int r = m17m_conv_get(&a->m, conv, p, &last_read, &f);
    if (r != M17S_OK) {
        return r;
    }
    draftctx_t c = { a, p, 0, 0 };
    r = m17s_iter(a->s, M17M_T_DRAFT, draft_cb, &c);
    if (r < 0) {
        return r;
    }
    if (c.found) {
        *slot = c.found;
        return M17S_OK;
    }
    if (!want_free) {
        return M17S_ERR_NOENT;
    }
    for (uint8_t i = 0; i < M17M_DRAFTS; i++) {
        if (!(c.used_mask & (1u << i))) {
            *slot = (uint8_t)(i + 1u);
            return M17S_OK;
        }
    }
    return M17S_ERR_QUOTA;   /* "draft limit reached" */
}

int m17a_draft_put(m17a_t *a, uint32_t conv, const char *utf8)
{
    uint8_t slot;
    int r = draft_slot(a, conv, true, &slot);
    if (r != M17S_OK) {
        return r;
    }
    char p[M17M_CALL_MAX + 1];
    uint32_t lr;
    uint8_t f;
    if ((r = m17m_conv_get(&a->m, conv, p, &lr, &f)) != M17S_OK || (r = stamp(a)) != M17S_OK) {
        return r;
    }
    return m17m_draft_put(&a->m, slot, p, utf8);
}

int m17a_draft_get(m17a_t *a, uint32_t conv, char *utf8, uint16_t cap)
{
    uint8_t slot;
    int r = draft_slot(a, conv, false, &slot);
    if (r != M17S_OK) {
        return r;
    }
    char p[M17M_CALL_MAX + 1];
    return m17m_draft_get(&a->m, slot, p, utf8, cap);
}

int m17a_draft_del(m17a_t *a, uint32_t conv)
{
    uint8_t slot;
    int r = draft_slot(a, conv, false, &slot);
    if (r != M17S_OK) {
        return r;
    }
    if ((r = stamp(a)) != M17S_OK) {
        return r;
    }
    return m17m_draft_del(&a->m, slot);
}

/* ---- preferences ---- */
typedef struct {
    uint8_t group, tag, dflt, lo, hi;
    size_t off;
} pref_t;

#define PF(g, t, f, d, l, h) { g, t, d, l, h, offsetof(m17a_prefs_t, f) }
#include <stddef.h>
static const pref_t prefs[] = {
    PF(M17M_G_LANG, 1, language, 0, 0, 1),
    PF(M17M_G_LANG, 2, text_dir, 0, 0, 2),
    PF(M17M_G_UI, 1, font_size, 1, 0, 2),
    PF(M17M_G_UI, 2, brightness, 80, 10, 100),
    PF(M17M_G_UI, 3, backlight_s, 15, 0, 120),
    PF(M17M_G_UI, 4, time_24h, 1, 0, 1),
    PF(M17M_G_AUDIO, 1, volume, 8, 0, 15),
    PF(M17M_G_AUDIO, 2, key_beep, 1, 0, 1),
    PF(M17M_G_AUDIO, 3, msg_tone, 1, 0, 4),
    PF(M17M_G_CODEC, 1, voice_codec, 0, 0, 1),
    PF(M17M_G_CODEC, 2, rec_codec, 1, 0, 1),
    PF(M17M_G_CODEC, 3, rec_max_s, 30, 5, 60),
};
#define NPREFS (sizeof(prefs) / sizeof(prefs[0]))

void m17a_prefs_default(m17a_prefs_t *p)
{
    for (size_t i = 0; i < NPREFS; i++) {
        ((uint8_t *)p)[prefs[i].off] = prefs[i].dflt;
    }
}

int m17a_prefs_load(m17a_t *a, m17a_prefs_t *p)
{
    m17a_prefs_default(p);
    for (size_t i = 0; i < NPREFS; i++) {
        uint8_t v, l;
        int r = m17m_set_get(&a->m, prefs[i].group, prefs[i].tag, &v, 1, &l);
        if (r == M17S_OK && l == 1 && v >= prefs[i].lo && v <= prefs[i].hi) {
            ((uint8_t *)p)[prefs[i].off] = v;
        } else if (r == M17S_OK || r == M17S_ERR_TOOBIG || r == M17S_ERR_CORRUPT) {
            a->prefs_invalid++;   /* the default stays */
        }
    }
    return M17S_OK;
}

int m17a_prefs_save(m17a_t *a, const m17a_prefs_t *p)
{
    for (size_t i = 0; i < NPREFS; i++) {
        uint8_t v = ((const uint8_t *)p)[prefs[i].off];
        if (v < prefs[i].lo || v > prefs[i].hi) {
            return M17S_ERR_INVAL;   /* nothing written */
        }
    }
    m17a_prefs_t cur;
    uint32_t inv = a->prefs_invalid;
    m17a_prefs_load(a, &cur);
    a->prefs_invalid = inv;
    for (size_t i = 0; i < NPREFS; i++) {
        uint8_t v = ((const uint8_t *)p)[prefs[i].off];
        uint8_t sv, l;
        bool stored = m17m_set_get(&a->m, prefs[i].group, prefs[i].tag, &sv, 1, &l) == M17S_OK && l == 1;
        if (stored && sv == v) {
            continue;
        }
        if (!stored && v == prefs[i].dflt) {
            continue;   /* a default needs no record */
        }
        int r = stamp(a);
        if (r == M17S_OK) {
            r = m17m_set_u8(&a->m, prefs[i].group, prefs[i].tag, v);
        }
        if (r != M17S_OK) {
            return r;
        }
    }
    return M17S_OK;
}

/* ---- voice clips ---- */
int m17a_voice_begin(m17a_t *a, uint32_t *id)
{
    int r = stamp(a);
    if (r != M17S_OK) {
        return r;
    }
    if (a->next_voice >= (1u << 24)) {
        return M17S_ERR_FULL;
    }
    r = m17s_blob_begin(a->s, M17M_T_VOICE, a->next_voice);
    if (r == M17S_OK) {
        *id = a->next_voice;
    }
    return r;
}

int m17a_voice_append(m17a_t *a, const void *frames, uint16_t len)
{
    return m17s_blob_append(a->s, frames, len);
}

int m17a_voice_commit(m17a_t *a, uint8_t codec, uint32_t duration_ms, m17a_time_t t, const char *peer, uint8_t flags,
                      uint32_t msg_id)
{
    if (!time_ok(t) || codec > M17A_CODEC_1600) {
        m17s_blob_abort(a->s);
        return M17S_ERR_INVAL;
    }
    m17m_voice_t v;
    memset(&v, 0, sizeof(v));
    v.codec = codec;
    v.duration_ms = duration_ms;
    v.time = t.value;
    v.time_q = t.quality;
    v.flags = flags & M17A_VF_STORED;   /* S3: nothing else is ever stored */
    if (v.flags != flags) {
        a->flags_dropped++;
    }
    v.msg_id = msg_id;
    if (peer) {
        upcase(peer, v.peer);
    }
    int r = m17m_voice_commit(&a->m, &v);
    if (r == M17S_OK) {
        a->next_voice++;
    }
    return r;
}

int m17a_voice_cancel(m17a_t *a)
{
    /* chunks already written stay on flash until GC, but without a meta record they are dropped at mount and never
     * listed: a cancelled clip is gone */
    return m17s_blob_abort(a->s);
}

int m17a_voice_get(m17a_t *a, uint32_t id, m17m_voice_t *meta, uint32_t *bytes)
{
    int r = m17m_voice_get(&a->m, id, meta, bytes);
    if (r == M17S_OK && (meta->flags & (uint8_t)~M17A_VF_STORED)) {
        meta->flags &= M17A_VF_STORED;
        a->flags_dropped++;
    }
    return r;
}

int m17a_voice_read(m17a_t *a, uint32_t id, uint32_t off, void *buf, uint32_t len)
{
    return m17s_blob_read(a->s, M17M_T_VOICE, id, off, buf, len);
}

typedef struct {
    uint32_t *ids;
    int max, n;
} vlist_t;

static int vlist_cb(void *ctx, const m17s_info_t *in)
{
    vlist_t *c = (vlist_t *)ctx;
    keep_desc(c->ids, c->max, &c->n, in->id);
    return 0;
}

int m17a_voice_list(m17a_t *a, uint32_t *ids, int max)
{
    vlist_t c = { ids, max, 0 };
    int r = m17s_iter(a->s, M17M_T_VOICE, vlist_cb, &c);
    return r < 0 ? r : c.n;
}

int m17a_voice_del(m17a_t *a, uint32_t id)
{
    int r = stamp(a);
    if (r != M17S_OK) {
        return r;
    }
    m17s_info_t in;
    if ((r = m17s_find(a->s, M17M_T_VOICE, id, &in)) != M17S_OK) {
        return r;
    }
    /* the voice id floor first (a cut after the deletion must not let the id come back) */
    if (id + 1u == a->next_voice) {
        uint8_t b[4];
        w32(b, id);
        if ((r = m17s_put(a->s, M17M_T_META, M17A_META_VOICE_FLOOR, 1, b, 4)) != M17S_OK) {
            return r;
        }
    }
    return m17s_blob_del(a->s, M17M_T_VOICE, id);
}

int m17a_voice_set_flags(m17a_t *a, uint32_t id, uint8_t set, uint8_t clear)
{
    /* the meta record is rewritten with the same blob header (m17s keeps the chunks: same type and id) */
    m17s_info_t in;
    if ((set | clear) & (uint8_t)~M17A_VF_STORED) {
        return M17S_ERR_INVAL;
    }
    int r = m17s_find(a->s, M17M_T_VOICE, id, &in);
    if (r != M17S_OK) {
        return r;
    }
    uint8_t b[64];
    if (in.len > sizeof(b) || in.len < 26u) {
        return M17S_ERR_CORRUPT;
    }
    r = m17s_read(a->s, &in, b, sizeof(b));
    if (r < 0) {
        return r;
    }
    uint8_t nf = (uint8_t)(((b[10 + 10] | set) & (uint8_t)~clear) & M17A_VF_STORED);
    if (nf == b[10 + 10]) {
        return M17S_OK;
    }
    b[10 + 10] = nf;
    if ((r = stamp(a)) != M17S_OK) {
        return r;
    }
    return m17s_blob_set_meta(a->s, M17M_T_VOICE, id, in.ver, b + 10, (uint16_t)(in.len - 10u));
}

typedef struct {
    m17a_t *a;
    uint32_t oldest;
    bool found;
} voldest_t;

static int voldest_cb(void *ctx, const m17s_info_t *in)
{
    voldest_t *c = (voldest_t *)ctx;
    uint8_t b[64];
    if (in->len > sizeof(b) || in->len < 26u || m17s_read(c->a->s, in, b, sizeof(b)) < 0) {
        return 0;
    }
    if (!(b[20] & M17A_VF_FAVORITE) && (!c->found || in->id < c->oldest)) {
        c->oldest = in->id;
        c->found = true;
    }
    return 0;
}

int m17a_voice_make_room(m17a_t *a, uint32_t bytes, uint32_t quota)
{
    for (int guard = 0; guard < 4096; guard++) {
        uint32_t live = m17s_cat_live(a->s, M17M_T_VOICE);
        if (live + bytes <= quota && bytes <= m17s_free_bytes(a->s)) {
            return M17S_OK;
        }
        voldest_t c = { a, 0, false };
        int r = m17s_iter(a->s, M17M_T_VOICE, voldest_cb, &c);
        if (r < 0) {
            return r;
        }
        if (!c.found) {
            return M17S_ERR_QUOTA;
        }
        if ((r = m17a_voice_del(a, c.oldest)) != M17S_OK) {
            return r;
        }
        a->m.retention_deleted++;
    }
    return M17S_ERR_QUOTA;
}

/* ---- recovery ---- */
typedef struct {
    m17a_t *a;
    uint32_t orphans[32];
    int n;
} rawctx_t;

static int raw_cb(void *ctx, const m17s_info_t *in)
{
    rawctx_t *c = (rawctx_t *)ctx;
    m17s_info_t mi;
    if (m17s_find(c->a->s, M17M_T_MSG, in->id, &mi) == M17S_ERR_NOENT && c->n < 32) {
        c->orphans[c->n++] = in->id;
    }
    return 0;
}

static int count_cb(void *ctx, const m17s_info_t *in)
{
    (void)in;
    (*(uint32_t *)ctx)++;
    return 0;
}

int m17a_recover(m17a_t *a, m17a_report_t *rep)
{
    memset(rep, 0, sizeof(*rep));
    uint8_t b[2];
    uint16_t len = 0;
    if (m17s_get(a->s, M17M_T_META, M17A_META_STAMP, b, sizeof(b), &len, NULL) == M17S_OK && len == 2) {
        rep->stored_major = b[0];
        rep->stored_minor = b[1];
    }
    int held = m17m_held_count(&a->m);
    if (held < 0) {
        return held;
    }
    rep->held = (uint32_t)held;
    m17s_iter(a->s, M17M_T_MSG, count_cb, &rep->messages);
    m17s_iter(a->s, M17M_T_CONV, count_cb, &rep->conversations);
    m17s_iter(a->s, M17M_T_DRAFT, count_cb, &rep->drafts);
    m17s_iter(a->s, M17M_T_VOICE, count_cb, &rep->voice_clips);
    rep->actions_resumed = 0;
    rep->loc_sharing = a->m.loc_sharing;
    rep->read_only = a->rdonly;
    if (!a->rdonly) {
        /* original bytes whose message is gone (a cut inside m17a_msg_del or retention) */
        for (;;) {
            rawctx_t c;
            memset(&c, 0, sizeof(c));
            c.a = a;
            int r = m17s_iter(a->s, M17A_T_RAW, raw_cb, &c);
            if (r < 0) {
                return r;
            }
            if (c.n == 0) {
                break;
            }
            for (int i = 0; i < c.n; i++) {
                if ((r = m17s_del(a->s, M17A_T_RAW, c.orphans[i])) != M17S_OK) {
                    return r;
                }
            }
        }
    }
    return M17S_OK;
}

/* ---- quotas ---- */
void m17a_default_cats(uint32_t area_bytes, m17s_cat_t *cats, int max)
{
    /* usable bytes are about area - 2 sectors; split: messages 45%, voice 35%, location 5%, drafts 3%, the rest free
     * for settings, conversations, quick replies, aliases and GC headroom */
    uint32_t u = area_bytes > 8192u ? area_bytes - 8192u : area_bytes / 2u;
    const m17s_cat_t t[] = {
        { M17M_T_MSG, u / 100u * 45u }, { M17M_T_VOICE, u / 100u * 35u }, { M17M_T_LOC, u / 100u * 5u },
        { M17M_T_DRAFT, u / 100u * 3u }, { M17A_T_RAW, u / 100u * 4u }, { M17S_T_NONE, 0 },
    };
    int n = (int)(sizeof(t) / sizeof(t[0]));
    for (int i = 0; i < n && i < max; i++) {
        cats[i] = t[i];
    }
    if (max > 0 && n > max) {
        cats[max - 1].type = M17S_T_NONE;
    }
}
