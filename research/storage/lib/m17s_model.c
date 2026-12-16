/* SPDX-License-Identifier: MIT */
/* m17m: application data model over m17s (research, Phase 18A). See m17s_model.h and docs/phase18a/DATA_MODEL.md. */
#include "m17s_model.h"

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

/* ---- UTF-8 (RFC 3629: no overlongs, no surrogates, nothing above U+10FFFF) ---- */
static uint32_t seq_len(const uint8_t *s, uint32_t n)
{
    uint8_t c = s[0];
    if (c < 0x80u) {
        return 1;
    }
    uint32_t need;
    uint32_t cp;
    if (c >= 0xC2u && c <= 0xDFu) {
        need = 2;
        cp = c & 0x1Fu;
    } else if (c >= 0xE0u && c <= 0xEFu) {
        need = 3;
        cp = c & 0x0Fu;
    } else if (c >= 0xF0u && c <= 0xF4u) {
        need = 4;
        cp = c & 0x07u;
    } else {
        return 0;
    }
    if (n < need) {
        return 0;
    }
    for (uint32_t i = 1; i < need; i++) {
        if ((s[i] & 0xC0u) != 0x80u) {
            return 0;
        }
        cp = cp << 6 | (s[i] & 0x3Fu);
    }
    if ((need == 3 && (cp < 0x800u || (cp >= 0xD800u && cp <= 0xDFFFu))) || (need == 4 && (cp < 0x10000u ||
                                                                                          cp > 0x10FFFFu))) {
        return 0;
    }
    return need;
}

bool m17m_utf8_valid(const char *str, uint32_t len)
{
    const uint8_t *s = (const uint8_t *)str;
    for (uint32_t i = 0; i < len;) {
        uint32_t k = seq_len(s + i, len - i);
        if (!k || (k == 1 && s[i] == 0)) {
            return false;
        }
        i += k;
    }
    return true;
}

uint32_t m17m_utf8_sanitize(const uint8_t *in, uint32_t len, char *out, uint32_t cap, uint8_t *flags)
{
    uint32_t o = 0;
    uint8_t f = 0;
    if (cap == 0) {
        return 0;
    }
    for (uint32_t i = 0; i < len;) {
        uint32_t k = seq_len(in + i, len - i);
        const uint8_t *src = in + i;
        static const uint8_t repl[3] = { 0xEF, 0xBF, 0xBD };
        uint32_t w = k;
        if (!k || (k == 1 && in[i] == 0)) {
            src = repl;
            w = 3;
            k = 1;
            f |= M17M_F_SANITIZED;
        }
        if (o + w > cap - 1u) {
            f |= M17M_F_CUT;
            break;
        }
        memcpy(out + o, src, w);
        o += w;
        i += k;
    }
    out[o] = 0;
    if (flags) {
        *flags = f;
    }
    return o;
}

uint32_t m17m_utf8_chars(const char *str, uint32_t len)
{
    uint32_t n = 0;
    for (uint32_t i = 0; i < len; i++) {
        n += ((uint8_t)str[i] & 0xC0u) != 0x80u;
    }
    return n;
}

/* M17 callsigns: the base-40 alphabet (letters, digits, '-', '/', '.'), at most 9 characters, upper case */
static int call_norm(const char *in, char *out)
{
    size_t n = in ? strlen(in) : 0;
    if (n > M17M_CALL_MAX) {
        return M17S_ERR_INVAL;
    }
    for (size_t i = 0; i < n; i++) {
        char c = in[i];
        if (c >= 'a' && c <= 'z') {
            c = (char)(c - 'a' + 'A');
        }
        if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-' || c == '/' || c == '.')) {
            return M17S_ERR_INVAL;
        }
        out[i] = c;
    }
    out[n] = 0;
    return (int)n;
}

/* ---- message encoding ---- */
enum { TLV_CONV = 1, TLV_REPLY = 2, TLV_VOICE = 3 };

int m17m_msg_encode(const m17m_msg_t *m, uint8_t *out, uint16_t cap)
{
    char peer[M17M_CALL_MAX + 1];
    int pl = call_norm(m->peer, peer);
    if (pl < 0 || m->text_len > M17M_TEXT_MAX || !m17m_utf8_valid(m->text, m->text_len)) {
        return M17S_ERR_INVAL;
    }
    uint32_t need = 7u + 1u + (uint32_t)pl + 1u + m->text_len + (m->conv ? 6u : 0u) + (m->reply_to ? 6u : 0u) +
                    (m->voice_id ? 6u : 0u);
    if (need > cap) {
        return M17S_ERR_TOOBIG;
    }
    uint8_t *p = out;
    *p++ = m->flags;
    *p++ = m->state;
    w32(p, m->time);
    p += 4;
    *p++ = m->time_q;
    *p++ = (uint8_t)pl;
    memcpy(p, peer, (size_t)pl);
    p += pl;
    *p++ = (uint8_t)m->text_len;
    memcpy(p, m->text, m->text_len);
    p += m->text_len;
    const uint32_t v[3] = { m->conv, m->reply_to, m->voice_id };
    for (uint8_t t = 0; t < 3u; t++) {
        if (v[t]) {
            *p++ = (uint8_t)(t + 1u);
            *p++ = 4;
            w32(p, v[t]);
            p += 4;
        }
    }
    return (int)(p - out);
}

static bool too_long(uint32_t n)
{
    return n > M17M_TEXT_MAX;
}

/* Version 0 is the research predecessor layout, kept only to show migration:
 * flags, state, time u32, peer[9] (NUL padded), text length, text. */
static int decode_v0(const uint8_t *in, uint16_t len, m17m_msg_t *m)
{
    if (len < 16u || too_long(in[15]) || 16u + in[15] > len) {
        return M17S_ERR_CORRUPT;
    }
    m->flags = in[0];
    m->state = in[1];
    m->time = r32(in + 2);
    m->time_q = m->time == M17M_TIME_UNKNOWN ? M17M_TQ_UNKNOWN : M17M_TQ_HOST;
    memcpy(m->peer, in + 6, M17M_CALL_MAX);
    m->peer[M17M_CALL_MAX] = 0;
    uint8_t f = 0;
    m->text_len = (uint16_t)m17m_utf8_sanitize(in + 16, in[15], m->text, M17M_TEXT_MAX + 1u, &f);
    m->flags |= f;   /* older writers did not check UTF-8: invalid bytes become U+FFFD */
    return M17S_OK;
}

int m17m_msg_decode(uint8_t ver, const uint8_t *in, uint16_t len, m17m_msg_t *m)
{
    uint32_t id = m->id;
    memset(m, 0, sizeof(*m));
    m->id = id;
    m->stored_ver = ver;
    if (ver == 0) {
        return decode_v0(in, len, m);
    }
    if (ver > M17M_MSG_VER) {
        return M17S_ERR_NEWER;   /* kept as it is: never rewritten or interpreted by this firmware */
    }
    if (len < 9u) {
        return M17S_ERR_CORRUPT;
    }
    const uint8_t *p = in, *end = in + len;
    m->flags = *p++;
    m->state = *p++;
    m->time = r32(p);
    p += 4;
    m->time_q = *p++;
    uint8_t pl = *p++;
    if (pl > M17M_CALL_MAX || p + pl + 1 > end) {
        return M17S_ERR_CORRUPT;
    }
    memcpy(m->peer, p, pl);
    m->peer[pl] = 0;
    p += pl;
    uint8_t tl = *p++;
    if (too_long(tl) || p + tl > end) {
        return M17S_ERR_CORRUPT;
    }
    if (m17m_utf8_valid((const char *)p, tl)) {
        memcpy(m->text, p, tl);
        m->text[tl] = 0;
        m->text_len = tl;
    } else {
        uint8_t f = 0;
        m->text_len = (uint16_t)m17m_utf8_sanitize(p, tl, m->text, M17M_TEXT_MAX + 1u, &f);
        m->flags |= f;
    }
    p += tl;
    while (p + 2 <= end) {   /* optional fields; unknown tags are skipped */
        uint8_t t = p[0], l = p[1];
        if (p + 2 + l > end) {
            return M17S_ERR_CORRUPT;
        }
        if (l == 4 && t >= TLV_CONV && t <= TLV_VOICE) {
            uint32_t v = r32(p + 2);
            if (t == TLV_CONV) {
                m->conv = v;
            } else if (t == TLV_REPLY) {
                m->reply_to = v;
            } else {
                m->voice_id = v;
            }
        }
        p += 2 + l;
    }
    return p == end ? M17S_OK : M17S_ERR_CORRUPT;
}

/* ---- open ---- */
typedef struct {
    uint32_t max;
} maxctx_t;

static int max_cb(void *ctx, const m17s_info_t *in)
{
    maxctx_t *c = (maxctx_t *)ctx;
    c->max = in->id > c->max ? in->id : c->max;
    return 0;
}

static uint32_t max_id(m17s_t *s, uint8_t type)
{
    maxctx_t c = { 0 };
    m17s_iter(s, type, max_cb, &c);
    return c.max;
}

int m17m_open(m17m_t *m, m17s_t *s)
{
    memset(m, 0, sizeof(*m));
    m->s = s;
    uint8_t b[4];
    uint16_t len = 0;
    uint32_t floor = 0;
    if (m17s_get(s, M17M_T_META, 1, b, sizeof(b), &len, NULL) == M17S_OK && len == 4) {
        floor = r32(b);
    }
    uint32_t mx = max_id(s, M17M_T_MSG);
    uint32_t base = mx > floor ? mx : floor;
    /* saturate, never wrap: an exhausted (or forged) id space leaves next_id past M17M_ID_LAST, adds fail */
    m->next_id = base >= M17M_ID_LAST ? M17M_ID_LAST + 1u : base + 1u;
    uint32_t lx = max_id(s, M17M_T_LOC);
    m->next_loc = lx >= M17M_ID_LAST ? M17M_ID_LAST + 1u : lx + 1u;
    m->session_first = m->next_id;
    m->loc_sharing = false;   /* never restored */
    /* nothing else: open reads, never writes, and does not scan messages (m17m_held_count does, on demand) */
    return M17S_OK;
}

/* ---- messages HELD since an earlier session ----
 * held = delivery records saying PENDING + messages stored PENDING that have no delivery record. The second part is
 * found in rounds: collect up to HELD_ROUND stored-PENDING ids above a cursor (one scan), then drop those with a
 * delivery record (one scan). Cost: 1 + 2 x ceil(P / HELD_ROUND) scans for P stored-PENDING messages; RAM is fixed. */
#define HELD_ROUND 32u
typedef struct {
    m17s_t *s;
    uint32_t first, n, lo, ids[HELD_ROUND], cnt;
    uint8_t b[4];
} heldctx_t;

static int held_dlv_cb(void *ctx, const m17s_info_t *in)
{
    heldctx_t *c = (heldctx_t *)ctx;
    if ((in->id < c->first || in->id > M17M_ID_LAST) && in->len == 1u && m17s_read(c->s, in, c->b, 1) == 1 && c->b[0] == M17M_ST_PENDING) {
        c->n++;
    }
    return 0;
}

static int held_msg_cb(void *ctx, const m17s_info_t *in)
{
    heldctx_t *c = (heldctx_t *)ctx;
    if (in->id <= c->lo || (in->id >= c->first && in->id <= M17M_ID_LAST) || in->ver > M17M_MSG_VER || in->len < 2u) {
        return 0;
    }
    /* the state is byte 1 of both layouts; read it with its record's payload check */
    uint8_t buf[M17M_TEXT_MAX + 64];
    if (m17s_read(c->s, in, buf, sizeof(buf)) < 2) {
        return 0;
    }
    if (buf[1] != M17M_ST_PENDING) {
        return 0;
    }
    /* keep the HELD_ROUND smallest ids above the cursor */
    if (c->cnt < HELD_ROUND) {
        c->ids[c->cnt++] = in->id;
        return 0;
    }
    uint32_t mx = 0;
    for (uint32_t i = 1; i < HELD_ROUND; i++) {
        mx = c->ids[i] > c->ids[mx] ? i : mx;
    }
    if (in->id < c->ids[mx]) {
        c->ids[mx] = in->id;
    }
    return 0;
}

static int held_drop_cb(void *ctx, const m17s_info_t *in)
{
    heldctx_t *c = (heldctx_t *)ctx;
    for (uint32_t i = 0; i < c->cnt; i++) {
        if (c->ids[i] == in->id) {
            c->ids[i] = 0;
        }
    }
    return 0;
}

int m17m_held_count(m17m_t *m)
{
    static heldctx_t c;   /* 150 B; not reentrant, like the rest of the library */
    memset(&c, 0, sizeof(c));
    c.s = m->s;
    c.first = m->session_first;
    int r = m17s_iter(m->s, M17M_T_DLV, held_dlv_cb, &c);
    if (r < 0) {
        return r;
    }
    for (;;) {
        c.cnt = 0;
        r = m17s_iter(m->s, M17M_T_MSG, held_msg_cb, &c);
        if (r < 0) {
            return r;
        }
        if (c.cnt == 0) {
            break;
        }
        uint32_t top = 0;
        for (uint32_t i = 0; i < c.cnt; i++) {
            top = c.ids[i] > top ? c.ids[i] : top;
        }
        r = m17s_iter(m->s, M17M_T_DLV, held_drop_cb, &c);
        if (r < 0) {
            return r;
        }
        for (uint32_t i = 0; i < c.cnt; i++) {
            c.n += c.ids[i] != 0u;
        }
        if (c.cnt < HELD_ROUND) {
            break;
        }
        c.lo = top;
    }
    return (int)c.n;
}

/* ---- messages ---- */
typedef struct {
    uint32_t oldest;
    bool found;
    m17s_t *s;
} oldctx_t;

static int oldest_cb(void *ctx, const m17s_info_t *in)
{
    oldctx_t *c = (oldctx_t *)ctx;
    uint8_t flags;
    if (in->ver > M17M_MSG_VER || in->len < 1u) {
        return 0;   /* unknown versions are never deleted by retention */
    }
    uint8_t b[M17M_TEXT_MAX + 64];
    if (m17s_read(c->s, in, b, sizeof(b)) < 0) {
        return 0;
    }
    flags = b[0];
    if (!(flags & M17M_F_FAVORITE) && (!c->found || in->id < c->oldest)) {
        c->oldest = in->id;
        c->found = true;
    }
    return 0;
}

int m17m_msg_add(m17m_t *m, m17m_msg_t *msg)
{
    uint8_t b[M17M_TEXT_MAX + 64];
    if (m->next_id > M17M_ID_LAST) {
        return M17S_ERR_FULL;   /* id space exhausted: never wrap */
    }
    msg->id = m->next_id;
    int n = m17m_msg_encode(msg, b, sizeof(b));
    if (n < 0) {
        return n;
    }
    for (int tries = 0; tries < 64; tries++) {
        int r = m17s_put(m->s, M17M_T_MSG, msg->id, M17M_MSG_VER, b, (uint16_t)n);
        if (r == M17S_OK) {
            m->next_id++;
            return M17S_OK;
        }
        if (r != M17S_ERR_QUOTA) {
            return r;
        }
        oldctx_t c = { 0, false, m->s };
        m17s_iter(m->s, M17M_T_MSG, oldest_cb, &c);
        if (!c.found) {
            return r;
        }
        r = m17m_msg_del(m, c.oldest);
        if (r != M17S_OK) {
            return r;
        }
        m->retention_deleted++;
    }
    return M17S_ERR_QUOTA;
}

int m17m_msg_get(m17m_t *m, uint32_t id, m17m_msg_t *out)
{
    uint8_t b[M17M_TEXT_MAX + 64];
    uint16_t len;
    uint8_t ver;
    int r = m17s_get(m->s, M17M_T_MSG, id, b, sizeof(b), &len, &ver);
    if (r == M17S_ERR_TOOBIG) {
        m->unknown_versions++;
        return M17S_ERR_NEWER;
    }
    if (r != M17S_OK) {
        return r;
    }
    out->id = id;
    r = m17m_msg_decode(ver, b, len, out);
    if (r == M17S_ERR_NEWER) {
        m->unknown_versions++;
    }
    if (r != M17S_OK) {
        return r;
    }
    uint8_t st;
    uint16_t sl;
    if (m17s_get(m->s, M17M_T_DLV, id, &st, 1, &sl, NULL) == M17S_OK && sl == 1) {
        out->state = st;
    }
    /* nothing is sent after a restart without a new user action: PENDING from an earlier session reads as HELD */
    if (out->state == M17M_ST_PENDING && (id < m->session_first || id > M17M_ID_LAST)) {
        out->state = M17M_ST_HELD;
    }
    return M17S_OK;
}

int m17m_msg_set_state(m17m_t *m, uint32_t id, uint8_t state)
{
    if (state > M17M_ST_HELD) {
        return M17S_ERR_INVAL;
    }
    m17s_info_t in;
    int r = m17s_find(m->s, M17M_T_MSG, id, &in);
    if (r != M17S_OK) {
        return r;
    }
    return m17s_put(m->s, M17M_T_DLV, id, 1, &state, 1);
}

/* The layout of a current-version record is well formed (the checks of m17m_msg_decode without decoding) */
static bool msg_shape_ok(const uint8_t *b, uint16_t len)
{
    if (len < 9u) {
        return false;
    }
    uint32_t o = 8u + b[7];
    if (b[7] > M17M_CALL_MAX || o + 1u > len) {
        return false;
    }
    o += 1u + b[o];
    if (too_long(b[8u + b[7]]) || o > len) {
        return false;
    }
    while (o + 2u <= len) {
        o += 2u + b[o + 1u];
    }
    return o == len;
}

/* Read a stored message and write its current-version encoding into b. The decoded copy (m17m_msg_t, about 300 B)
 * lives only in this frame, which is gone before the caller's m17s_put can run the garbage collector: kept out of
 * line on purpose (Phase 18B stack reduction, docs/phase18b/MEMORY_BUDGET.md). */
M17S_NOINLINE static int msg_reencode(m17m_t *m, uint32_t id, uint8_t *b, uint16_t cap, uint8_t set, uint8_t clear)
{
    uint16_t len;
    uint8_t ver;
    m17m_msg_t msg;
    int r = m17s_get(m->s, M17M_T_MSG, id, b, cap, &len, &ver);
    if (r != M17S_OK) {
        return r;
    }
    msg.id = id;
    r = m17m_msg_decode(ver, b, len, &msg);
    if (r != M17S_OK) {
        return r;
    }
    msg.flags = (uint8_t)((msg.flags | set) & (uint8_t)~clear);
    return m17m_msg_encode(&msg, b, cap);
}

int m17m_msg_set_flags(m17m_t *m, uint32_t id, uint8_t set, uint8_t clear)
{
    /* rewrite the stored record itself (its base state stays; a delivery record keeps overriding it). A record of the
     * current version is patched in place: only its flags byte changes, so unknown optional fields and the original
     * text bytes are kept exactly (Phase 18B; before, the record was decoded and re-encoded). */
    uint8_t b[M17M_TEXT_MAX + 64];
    uint16_t len;
    uint8_t ver;
    int r = m17s_get(m->s, M17M_T_MSG, id, b, sizeof(b), &len, &ver);
    if (r == M17S_ERR_TOOBIG) {
        return M17S_ERR_NEWER;
    }
    if (r != M17S_OK) {
        return r;
    }
    if (ver > M17M_MSG_VER) {
        return M17S_ERR_NEWER;   /* never rewritten by this firmware */
    }
    int n = len;
    if (ver == M17M_MSG_VER) {
        if (!msg_shape_ok(b, len)) {
            return M17S_ERR_CORRUPT;
        }
        b[0] = (uint8_t)((b[0] | set) & (uint8_t)~clear);
    } else {
        n = msg_reencode(m, id, b, sizeof(b), set, clear);
        if (n < 0) {
            return n;
        }
    }
    return m17s_put(m->s, M17M_T_MSG, id, M17M_MSG_VER, b, (uint16_t)n);
}

int m17m_msg_del(m17m_t *m, uint32_t id)
{
    m17s_info_t in;
    int r = m17s_find(m->s, M17M_T_MSG, id, &in);
    if (r != M17S_OK) {
        return r;
    }
    /* The id floor goes first: a deleted newest id is never handed out again. Written after the deletion, a power cut
     * between the two let the next boot hand the deleted id out again (Phase 18B endurance, seed 3). */
    if (id + 1u == m->next_id) {
        uint8_t b[4];
        w32(b, id);
        if ((r = m17s_put(m->s, M17M_T_META, 1, 1, b, 4)) != M17S_OK) {
            return r;
        }
    }
    r = m17s_del(m->s, M17M_T_MSG, id);
    if (r != M17S_OK) {
        return r;
    }
    m17s_del(m->s, M17M_T_DLV, id);   /* may not exist */
    return M17S_OK;
}

typedef struct {
    uint32_t before;
    uint32_t *ids;
    int max, n;
} listctx_t;

static int list_cb(void *ctx, const m17s_info_t *in)
{
    listctx_t *c = (listctx_t *)ctx;
    if (c->before && in->id >= c->before) {
        return 0;
    }
    /* keep the max largest ids, sorted descending */
    int pos = c->n;
    while (pos > 0 && c->ids[pos - 1] < in->id) {
        pos--;
    }
    if (pos >= c->max) {
        return 0;
    }
    int last = c->n < c->max ? c->n : c->max - 1;
    for (int i = last; i > pos; i--) {
        c->ids[i] = c->ids[i - 1];
    }
    c->ids[pos] = in->id;
    if (c->n < c->max) {
        c->n++;
    }
    return 0;
}

int m17m_msg_list(m17m_t *m, uint32_t before_id, uint32_t *ids, int max)
{
    listctx_t c = { before_id, ids, max, 0 };
    if (max <= 0) {
        return 0;
    }
    int r = m17s_iter(m->s, M17M_T_MSG, list_cb, &c);
    return r < 0 ? r : c.n;
}

static int count_cb(void *ctx, const m17s_info_t *in)
{
    (void)in;
    (*(int *)ctx)++;
    return 0;
}

int m17m_msg_count(m17m_t *m)
{
    int n = 0;
    int r = m17s_iter(m->s, M17M_T_MSG, count_cb, &n);
    return r < 0 ? r : n;
}

#define MIG_ROUND 16u   /* ids collected per scan (Phase 18B: 16, was 64; 64 B instead of 256 B on the stack) */
typedef struct {
    uint32_t ids[MIG_ROUND];
    int n;
} migctx_t;

static int mig_cb(void *ctx, const m17s_info_t *in)
{
    migctx_t *c = (migctx_t *)ctx;
    if (in->ver < M17M_MSG_VER && c->n < (int)MIG_ROUND) {
        c->ids[c->n++] = in->id;
    }
    return 0;
}

int m17m_msg_migrate_all(m17m_t *m)
{
    int done = 0;
    for (;;) {
        migctx_t c;
        c.n = 0;
        int r = m17s_iter(m->s, M17M_T_MSG, mig_cb, &c);
        if (r < 0) {
            return r;
        }
        if (c.n == 0) {
            return done;
        }
        for (int i = 0; i < c.n; i++) {
            uint8_t b[M17M_TEXT_MAX + 64];
            int n = msg_reencode(m, c.ids[i], b, sizeof(b), 0, 0);
            if (n < 0) {
                return n;
            }
            r = m17s_put(m->s, M17M_T_MSG, c.ids[i], M17M_MSG_VER, b, (uint16_t)n);
            if (r != M17S_OK) {
                return r;
            }
            done++;
        }
    }
}

/* ---- drafts, quick replies ---- */
int m17m_draft_put(m17m_t *m, uint8_t slot, const char *peer, const char *text)
{
    uint8_t b[2 + M17M_CALL_MAX + M17M_TEXT_MAX];
    char p[M17M_CALL_MAX + 1];
    int pl = call_norm(peer, p);
    size_t tl = strlen(text);
    if (slot == 0 || slot > M17M_DRAFTS || pl < 0 || tl > M17M_TEXT_MAX || !m17m_utf8_valid(text, (uint32_t)tl)) {
        return M17S_ERR_INVAL;
    }
    b[0] = (uint8_t)pl;
    memcpy(b + 1, p, (size_t)pl);
    b[1 + pl] = (uint8_t)tl;
    memcpy(b + 2 + pl, text, tl);
    return m17s_put(m->s, M17M_T_DRAFT, slot, 1, b, (uint16_t)(2u + (unsigned)pl + tl));
}

int m17m_draft_get(m17m_t *m, uint8_t slot, char *peer, char *text, uint16_t cap)
{
    uint8_t b[2 + M17M_CALL_MAX + M17M_TEXT_MAX];
    uint16_t len;
    int r = m17s_get(m->s, M17M_T_DRAFT, slot, b, sizeof(b), &len, NULL);
    if (r != M17S_OK) {
        return r;
    }
    uint8_t pl = b[0];
    if (pl > M17M_CALL_MAX || 2u + pl > len || 2u + pl + b[1 + pl] > len) {
        return M17S_ERR_CORRUPT;
    }
    uint8_t tl = b[1 + pl];
    if (tl + 1u > cap) {
        return M17S_ERR_TOOBIG;
    }
    memcpy(peer, b + 1, pl);
    peer[pl] = 0;
    memcpy(text, b + 2 + pl, tl);
    text[tl] = 0;
    return M17S_OK;
}

int m17m_draft_del(m17m_t *m, uint8_t slot)
{
    return m17s_del(m->s, M17M_T_DRAFT, slot);
}

int m17m_quick_put(m17m_t *m, uint8_t id, const char *text)
{
    size_t tl = strlen(text);
    if (id == 0 || id > 99u || tl == 0 || tl > M17M_QUICK_MAX || !m17m_utf8_valid(text, (uint32_t)tl)) {
        return M17S_ERR_INVAL;
    }
    return m17s_put(m->s, M17M_T_QUICK, id, 1, text, (uint16_t)tl);
}

int m17m_quick_get(m17m_t *m, uint8_t id, char *text, uint16_t cap)
{
    uint16_t len;
    if (cap < 2) {
        return M17S_ERR_TOOBIG;
    }
    int r = m17s_get(m->s, M17M_T_QUICK, id, text, (uint16_t)(cap - 1u), &len, NULL);
    if (r == M17S_OK) {
        text[len] = 0;
    }
    return r;
}

int m17m_quick_del(m17m_t *m, uint8_t id)
{
    return m17s_del(m->s, M17M_T_QUICK, id);
}

/* ---- aliases (looked up by callsign) ---- */
typedef struct {
    m17s_t *s;
    const char *call;
    uint32_t id, max;
    bool found;
} aliasctx_t;

static int alias_cb(void *ctx, const m17s_info_t *in)
{
    aliasctx_t *c = (aliasctx_t *)ctx;
    uint8_t b[2 + M17M_CALL_MAX + M17M_ALIAS_MAX];
    c->max = in->id > c->max ? in->id : c->max;
    if (m17s_read(c->s, in, b, sizeof(b)) < 0 || b[0] > M17M_CALL_MAX) {
        return 0;
    }
    if (strlen(c->call) == b[0] && memcmp(b + 1, c->call, b[0]) == 0) {
        c->id = in->id;
        c->found = true;
    }
    return 0;
}

static int alias_lookup(m17m_t *m, const char *call, aliasctx_t *c)
{
    c->s = m->s;
    c->call = call;
    c->id = 0;
    c->max = 0;
    c->found = false;
    int r = m17s_iter(m->s, M17M_T_ALIAS, alias_cb, c);
    return r < 0 ? r : M17S_OK;
}

int m17m_alias_put(m17m_t *m, const char *callsign, const char *alias)
{
    char call[M17M_CALL_MAX + 1];
    int cl = call_norm(callsign, call);
    size_t al = strlen(alias);
    if (cl <= 0 || al == 0 || al > M17M_ALIAS_MAX || !m17m_utf8_valid(alias, (uint32_t)al)) {
        return M17S_ERR_INVAL;
    }
    aliasctx_t c;
    int r = alias_lookup(m, call, &c);
    if (r != M17S_OK) {
        return r;
    }
    uint8_t b[2 + M17M_CALL_MAX + M17M_ALIAS_MAX];
    b[0] = (uint8_t)cl;
    memcpy(b + 1, call, (size_t)cl);
    b[1 + cl] = (uint8_t)al;
    memcpy(b + 2 + cl, alias, al);
    return m17s_put(m->s, M17M_T_ALIAS, c.found ? c.id : c.max + 1u, 1, b, (uint16_t)(2u + (unsigned)cl + al));
}

int m17m_alias_find(m17m_t *m, const char *callsign, char *alias, uint16_t cap)
{
    char call[M17M_CALL_MAX + 1];
    if (call_norm(callsign, call) <= 0) {
        return M17S_ERR_INVAL;
    }
    aliasctx_t c;
    int r = alias_lookup(m, call, &c);
    if (r != M17S_OK) {
        return r;
    }
    if (!c.found) {
        return M17S_ERR_NOENT;
    }
    uint8_t b[2 + M17M_CALL_MAX + M17M_ALIAS_MAX];
    uint16_t len;
    r = m17s_get(m->s, M17M_T_ALIAS, c.id, b, sizeof(b), &len, NULL);
    if (r != M17S_OK) {
        return r;
    }
    uint8_t al = b[1 + b[0]];
    if (al + 1u > cap) {
        return M17S_ERR_TOOBIG;
    }
    memcpy(alias, b + 2 + b[0], al);
    alias[al] = 0;
    return M17S_OK;
}

int m17m_alias_del(m17m_t *m, const char *callsign)
{
    char call[M17M_CALL_MAX + 1];
    if (call_norm(callsign, call) <= 0) {
        return M17S_ERR_INVAL;
    }
    aliasctx_t c;
    int r = alias_lookup(m, call, &c);
    if (r != M17S_OK) {
        return r;
    }
    return c.found ? m17s_del(m->s, M17M_T_ALIAS, c.id) : M17S_ERR_NOENT;
}

/* ---- conversations ---- */
int m17m_conv_put(m17m_t *m, uint32_t conv, const char *peer, uint32_t last_read, uint8_t flags)
{
    char p[M17M_CALL_MAX + 1];
    int pl = call_norm(peer, p);
    if (conv == 0 || pl < 0) {
        return M17S_ERR_INVAL;
    }
    uint8_t b[6 + M17M_CALL_MAX];
    b[0] = (uint8_t)pl;
    memcpy(b + 1, p, (size_t)pl);
    w32(b + 1 + pl, last_read);
    b[5 + pl] = flags;
    return m17s_put(m->s, M17M_T_CONV, conv, 1, b, (uint16_t)(6 + pl));
}

int m17m_conv_get(m17m_t *m, uint32_t conv, char *peer, uint32_t *last_read, uint8_t *flags)
{
    uint8_t b[6 + M17M_CALL_MAX];
    uint16_t len;
    int r = m17s_get(m->s, M17M_T_CONV, conv, b, sizeof(b), &len, NULL);
    if (r != M17S_OK) {
        return r;
    }
    if (b[0] > M17M_CALL_MAX || len != 6u + b[0]) {
        return M17S_ERR_CORRUPT;
    }
    memcpy(peer, b + 1, b[0]);
    peer[b[0]] = 0;
    *last_read = r32(b + 1 + b[0]);
    *flags = b[5 + b[0]];
    return M17S_OK;
}

/* ---- settings ---- */
static bool forbidden(uint8_t group, uint8_t tag)
{
    return (tag >= M17M_TAG_FORBIDDEN_LO && tag <= M17M_TAG_FORBIDDEN_HI) ||
           (group == M17M_G_LOCATION && tag == M17M_TAG_LOC_SHARING);
}

/* A well-formed TLV list? */
static bool tlv_ok(const uint8_t *b, uint16_t len)
{
    uint16_t o = 0;
    while (o + 2u <= len) {
        o = (uint16_t)(o + 2u + b[o + 1u]);
    }
    return o == len;
}

int m17m_set_get(m17m_t *m, uint8_t group, uint8_t tag, uint8_t *val, uint8_t cap, uint8_t *len)
{
    uint8_t b[M17M_SET_MAX];
    uint16_t n;
    if (forbidden(group, tag)) {
        m->ignored_tags++;
        return M17S_ERR_NOENT;   /* never read back, whatever is stored */
    }
    int r = m17s_get(m->s, M17M_T_SET, group, b, sizeof(b), &n, NULL);
    if (r != M17S_OK) {
        return r;
    }
    if (!tlv_ok(b, n)) {
        return M17S_ERR_CORRUPT;   /* defaults apply; nothing half-read is used */
    }
    for (uint16_t o = 0; o < n; o = (uint16_t)(o + 2u + b[o + 1u])) {
        if (b[o] == tag) {
            if (b[o + 1u] > cap) {
                return M17S_ERR_TOOBIG;
            }
            memcpy(val, b + o + 2u, b[o + 1u]);
            *len = b[o + 1u];
            return M17S_OK;
        }
    }
    return M17S_ERR_NOENT;
}

int m17m_set_put(m17m_t *m, uint8_t group, uint8_t tag, const uint8_t *val, uint8_t len)
{
    if (forbidden(group, tag) || group == 0) {
        return M17S_ERR_INVAL;
    }
    /* one buffer, compacted in place (Phase 18B: was two 128-byte buffers) */
    uint8_t b[M17S_SET_BUF];
    uint16_t n = 0, o2 = 0;
    if (m17s_get(m->s, M17M_T_SET, group, b, M17M_SET_MAX, &n, NULL) != M17S_OK || !tlv_ok(b, n)) {
        n = 0;
    }
    for (uint16_t o = 0; o < n;) {
        uint16_t l = (uint16_t)(2u + b[o + 1u]);
        if (b[o] != tag) {
            if (forbidden(group, b[o])) {
                m->ignored_tags++;   /* dropped on rewrite */
            } else {
                memmove(b + o2, b + o, l);   /* unknown tags are kept; o2 <= o, so nothing unread is overwritten */
                o2 = (uint16_t)(o2 + l);
            }
        }
        o = (uint16_t)(o + l);
    }
    if (o2 + 2u + len > M17M_SET_MAX) {
        return M17S_ERR_TOOBIG;
    }
    b[o2] = tag;
    b[o2 + 1u] = len;
    memcpy(b + o2 + 2u, val, len);
    return m17s_put(m->s, M17M_T_SET, group, 1, b, (uint16_t)(o2 + 2u + len));
}

int m17m_set_u8(m17m_t *m, uint8_t group, uint8_t tag, uint8_t v)
{
    return m17m_set_put(m, group, tag, &v, 1);
}

uint8_t m17m_get_u8(m17m_t *m, uint8_t group, uint8_t tag, uint8_t dflt)
{
    uint8_t v, l;
    return m17m_set_get(m, group, tag, &v, 1, &l) == M17S_OK && l == 1 ? v : dflt;
}

/* ---- location ---- */
void m17m_loc_sharing(m17m_t *m, bool on)
{
    m->loc_sharing = on;   /* RAM only, by design */
}

#define LOC_ROUND 16u   /* Phase 18B: 16 ids per scan (was 64) */
typedef struct {
    uint32_t ids[LOC_ROUND];
    int n;
    uint32_t oldest;
    bool any;
} locctx_t;

static int loc_cb(void *ctx, const m17s_info_t *in)
{
    locctx_t *c = (locctx_t *)ctx;
    if (c->n < (int)LOC_ROUND) {
        c->ids[c->n++] = in->id;
    }
    if (!c->any || in->id < c->oldest) {
        c->oldest = in->id;
        c->any = true;
    }
    return 0;
}

int m17m_loc_consent(m17m_t *m, bool on)
{
    int r = m17m_set_u8(m, M17M_G_LOCATION, M17M_TAG_LOC_HISTORY, on ? 1u : 0u);
    if (r != M17S_OK || on) {
        return r;
    }
    for (;;) {   /* consent withdrawn: delete every fix */
        locctx_t c;
        memset(&c, 0, sizeof(c));
        r = m17s_iter(m->s, M17M_T_LOC, loc_cb, &c);
        if (r < 0) {
            return r;
        }
        if (c.n == 0) {
            return M17S_OK;
        }
        for (int i = 0; i < c.n; i++) {
            r = m17s_del(m->s, M17M_T_LOC, c.ids[i]);
            if (r != M17S_OK) {
                return r;
            }
        }
    }
}

int m17m_loc_add(m17m_t *m, const m17m_fix_t *f)
{
    if (m17m_get_u8(m, M17M_G_LOCATION, M17M_TAG_LOC_HISTORY, 0) != 1u) {
        return M17S_ERR_RDONLY;   /* no consent: nothing is kept */
    }
    uint8_t b[17];
    if (m->next_loc > M17M_ID_LAST) {
        return M17S_ERR_FULL;
    }
    w32(b, (uint32_t)f->lat_e7);
    w32(b + 4, (uint32_t)f->lon_e7);
    b[8] = (uint8_t)f->alt_m;
    b[9] = (uint8_t)((uint16_t)f->alt_m >> 8);
    b[10] = f->fix;
    w32(b + 11, f->time);
    b[15] = f->time_q;
    b[16] = 0;
    for (int tries = 0; tries < 8; tries++) {
        int r = m17s_put(m->s, M17M_T_LOC, m->next_loc, 1, b, 16);
        if (r == M17S_OK) {
            m->next_loc++;
            return r;
        }
        if (r != M17S_ERR_QUOTA) {
            return r;
        }
        locctx_t c;
        memset(&c, 0, sizeof(c));
        m17s_iter(m->s, M17M_T_LOC, loc_cb, &c);   /* a ring: the oldest fix goes */
        if (!c.any) {
            return r;
        }
        r = m17s_del(m->s, M17M_T_LOC, c.oldest);
        if (r != M17S_OK) {
            return r;
        }
        m->retention_deleted++;
    }
    return M17S_ERR_QUOTA;
}

int m17m_loc_count(m17m_t *m)
{
    int n = 0;
    int r = m17s_iter(m->s, M17M_T_LOC, count_cb, &n);
    return r < 0 ? r : n;
}

/* ---- voice ---- */
int m17m_voice_begin(m17m_t *m, uint32_t *id)
{
    *id = max_id(m->s, M17M_T_VOICE) + 1u;
    return m17s_blob_begin(m->s, M17M_T_VOICE, *id);
}

int m17m_voice_append(m17m_t *m, const void *frames, uint16_t len)
{
    return m17s_blob_append(m->s, frames, len);
}

int m17m_voice_commit(m17m_t *m, const m17m_voice_t *v)
{
    uint8_t b[16 + M17M_CALL_MAX + 4];
    char p[M17M_CALL_MAX + 1];
    int pl = call_norm(v->peer, p);
    if (pl < 0 || v->codec > 1u) {
        m17s_blob_abort(m->s);
        return M17S_ERR_INVAL;
    }
    b[0] = v->codec;
    w32(b + 1, v->duration_ms);
    w32(b + 5, v->time);
    b[9] = v->time_q;
    b[10] = v->flags;
    w32(b + 11, v->msg_id);
    b[15] = (uint8_t)pl;
    memcpy(b + 16, p, (size_t)pl);
    return m17s_blob_commit(m->s, 1, b, (uint16_t)(16 + pl));
}

int m17m_voice_get(m17m_t *m, uint32_t id, m17m_voice_t *v, uint32_t *bytes)
{
    uint8_t b[10 + 16 + M17M_CALL_MAX + 4];
    uint16_t len;
    int r = m17s_get(m->s, M17M_T_VOICE, id, b, sizeof(b), &len, NULL);
    if (r != M17S_OK) {
        return r;
    }
    const uint8_t *p = b + 10;   /* after the blob header */
    if (len < 26u || p[15] > M17M_CALL_MAX || len != 26u + p[15]) {
        return M17S_ERR_CORRUPT;
    }
    memset(v, 0, sizeof(*v));
    v->codec = p[0];
    v->duration_ms = r32(p + 1);
    v->time = r32(p + 5);
    v->time_q = p[9];
    v->flags = p[10];
    v->msg_id = r32(p + 11);
    memcpy(v->peer, p + 16, p[15]);
    *bytes = r32(b + 2);
    return M17S_OK;
}
