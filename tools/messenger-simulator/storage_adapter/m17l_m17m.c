/* SPDX-License-Identifier: MIT */
/*
 * Phase 19B.4: the messenger's local data on the Phase 18A record model (HOST and SIMULATION only; the contract is
 * docs/phase19b/STORAGE_ADAPTER.md). It uses only the public m17m API of research/storage/lib, which it never changes.
 */
#include "m17l_m17m.h"

#include <stdio.h>
#include <string.h>

#include "m17l_apps.h"

#if defined(__has_include)
#if __has_include("m17a.h")
#include "m17a.h"
/* one persistence contract (Phase 25.1): the adapter's numbers are m17a@1.1's */
_Static_assert(M17LA_CONV_EVERYONE == M17A_CONV_EVERYONE && M17LA_CONV_UNKNOWN == M17A_CONV_UNKNOWN &&
               M17LA_CONV_FIRST == M17A_CONV_FIRST, "conversation ids differ from m17a");
_Static_assert(M17LA_CONV_FAV == M17A_CF_FAVORITE && M17LA_CONV_DIRECT == M17A_CF_DIRECT &&
               (M17LA_CONV_DIRECT & M17A_CF_MUTED) == 0, "conversation flags differ from m17a");
_Static_assert(M17LA_META_CONV_FLOOR == M17A_META_CONV_FLOOR, "META 4 differs from m17a");
#endif
#endif

/* ---- mapping ------------------------------------------------------------------------------------------------------ */

uint8_t m17la_state_to_store(uint8_t s)
{
    switch (s) {
    case M17L_MSG_QUEUED:
    case M17L_MSG_SENDING: return M17M_ST_PENDING;     /* read back as HELD in the next session */
    case M17L_MSG_SENT: return M17M_ST_SENT;
    case M17L_MSG_DELIVERED: return M17M_ST_DELIVERED;
    default: return M17M_ST_FAILED;
    }
}

/* the stored state back to the RAM model. HELD and PENDING never load as waiting: the radio forgot them, and nothing
 * goes out again without the operator. FAILED with no reason and no stamp reads "uncertain after a restart"
 * (m17l_conv_ds); a stored FAILED keeps "failed" with the generic reason */
static void state_from_store(uint8_t st, m17l_msg_t *e, uint16_t *held)
{
    e->why = M17L_WHY_NONE;
    switch (st) {
    case M17M_ST_SENT: e->state = M17L_MSG_SENT; break;
    case M17M_ST_DELIVERED: e->state = M17L_MSG_DELIVERED; break;
    case M17M_ST_FAILED: e->state = M17L_MSG_FAILED, e->why = M17L_WHY_REFUSED; break;
    case M17M_ST_UNKNOWN: e->state = M17L_MSG_SENT; break;     /* no receipt in time: the view shows the wait ended */
    case M17M_ST_PENDING:
    case M17M_ST_HELD:
    default:
        e->state = M17L_MSG_FAILED;
        (*held)++;
        break;
    }
}

/* a callsign as m17m stores it: "ALL" for broadcast, "" for unknown. False: an address m17m cannot hold (the hash
 * space, "#xxxxxx"), which is then not persisted */
static bool call_of(uint64_t addr, char out[12])
{
    if (addr == 0 || addr == M17L_CONV_UNKNOWN) {
        out[0] = '\0';
        return true;
    }
    m17l_addr_text(addr, out);
    return out[0] != '#';
}

static uint64_t addr_of(const char *call)
{
    uint64_t v = 0;
    if (call[0] == '\0' || !m17l_addr_parse(call, &v))
        return 0;
    return v;
}

/* ---- conversation ids ------------------------------------------------------------------------------------------ */

typedef struct {
    m17m_t *m;
    uint64_t want;          /* the conversation's key (m17l_conv_peer) */
    uint32_t found, max;
} convfind_t;

static int conv_cb(void *ctx, const m17s_info_t *info)
{
    convfind_t *c = ctx;
    if (info->id > c->max)
        c->max = info->id;
    if (info->id < M17LA_CONV_FIRST || c->found != 0)
        return 0;
    char p[M17M_CALL_MAX + 1];
    uint32_t lr;
    uint8_t fl;
    if (m17m_conv_get(c->m, info->id, p, &lr, &fl) == M17S_OK && p[0] != '\0' && addr_of(p) == c->want)
        c->found = info->id;
    return 0;
}

/* the highest conversation id stored (M17LA_CONV_FIRST - 1: none); conversation ids are never reused */
static uint32_t conv_max(m17m_t *m)
{
    convfind_t c = { m, 0, 1u, M17LA_CONV_FIRST - 1u };     /* found != 0: only the maximum is collected */
    (void)m17s_iter(m->s, M17M_T_CONV, conv_cb, &c);
    return c.max;
}

/* the deletion floor the 18B contract keeps (META 4): ids at or below it are never handed out again */
static uint32_t conv_floor(m17m_t *m)
{
    uint8_t b[4];
    uint16_t len = 0;
    if (m17s_get(m->s, M17M_T_META, M17LA_META_CONV_FLOOR, b, sizeof b, &len, NULL) != M17S_OK || len != 4)
        return 0;
    return (uint32_t)b[0] | (uint32_t)b[1] << 8 | (uint32_t)b[2] << 16 | (uint32_t)b[3] << 24;
}

uint32_t m17la_conv_id(const m17la_t *a, uint64_t key)
{
    if (key == M17L_CONV_BCAST)
        return M17LA_CONV_EVERYONE;
    if (key == M17L_CONV_UNKNOWN || key == 0)
        return M17LA_CONV_UNKNOWN;
    convfind_t c = { a->m, key, 0, M17LA_CONV_FIRST - 1u };
    (void)m17s_iter(a->m->s, M17M_T_CONV, conv_cb, &c);
    if (c.found != 0)
        return c.found;
    uint32_t fl = conv_floor(a->m);
    return (fl > c.max ? fl : c.max) + 1u;
}

/* ---- save ---------------------------------------------------------------------------------------------------------- */

void m17la_init(m17la_t *a, m17m_t *m)
{
    memset(a, 0, sizeof *a);
    a->m = m;
    a->unavailable = m == NULL;
}

static int track(m17la_t *a, uint32_t local)
{
    for (unsigned i = 0; i < a->n; i++)
        if (a->local[i] == local)
            return (int)i;
    return -1;
}

static bool still_there(const m17l_msgr_t *g, uint32_t local)
{
    for (unsigned i = 0; i < g->n_inbox; i++)
        if (g->inbox[i].local == local)
            return true;
    for (unsigned i = 0; i < g->n_sent; i++)
        if (g->sent[i].local == local)
            return true;
    return false;
}

#define TRY(x)                                                                                                       \
    do {                                                                                                             \
        int r_ = (x);                                                                                                \
        a->writes++;                                                                                                 \
        if (r_ != M17S_OK) {                                                                                         \
            a->write_errors++;                                                                                       \
            return r_;                                                                                               \
        }                                                                                                            \
    } while (0)

static uint8_t store_flags(const m17la_model_t *x, const m17l_msg_t *e, bool out)
{
    uint8_t f = out ? M17M_F_OUT : 0u;
    if (!out && (e->flags & M17L_MSG_F_UNREAD))
        f |= M17M_F_UNREAD;
    if (m17l_conv_fav_msg(x->st, e->local))
        f |= M17M_F_FAVORITE;
    if (e->flags & M17L_MSG_F_ACKREQ)
        f |= M17M_F_ACKREQ;
    if (e->flags & M17L_MSG_F_CUT)
        f |= M17M_F_CUT;
    return f;
}

static int save_msg(m17la_t *a, const m17la_model_t *x, const m17l_msg_t *e, bool out)
{
    uint8_t st = out ? m17la_state_to_store(e->state) : (uint8_t)M17M_ST_NONE, fl = store_flags(x, e, out);
    int k = track(a, e->local);
    if (k >= 0) {
        if (a->id[k] == 0)
            return M17S_OK;     /* retention removed its record: shown in RAM, no longer stored */
        int r = M17S_OK;
        if (a->state[k] != st)
            r = m17m_msg_set_state(a->m, a->id[k], st);
        if (r == M17S_OK && a->flags[k] != fl)
            r = m17m_msg_set_flags(a->m, a->id[k], fl, (uint8_t)~fl);
        a->writes++;
        if (r == M17S_ERR_NOENT) {
            a->id[k] = 0;       /* m17m retention deleted it to make room for a newer message */
            return M17S_OK;
        }
        if (r != M17S_OK) {
            a->write_errors++;
            return r;
        }
        a->state[k] = st, a->flags[k] = fl;
        return M17S_OK;
    }
    if (a->n >= M17L_CONV_ROWS)
        return M17S_ERR_FULL;
    m17m_msg_t s;
    memset(&s, 0, sizeof s);
    char call[12];
    /* an incoming broadcast keeps its sender; an own broadcast is "to ALL" */
    if (!call_of(e->peer, call))
        return M17S_OK;     /* the hash space: not persisted (STORAGE_ADAPTER.md, limits) */
    strcpy(s.peer, call);
    s.flags = fl;
    s.state = st;
    s.time = M17M_TIME_UNKNOWN;     /* the RAM stamps are uptime, not a date: never stored as one */
    s.time_q = M17M_TQ_UNKNOWN;
    /* a received message whose destination was not recorded (an older image) is stored without a conversation, so
     * load reports it as "not recorded" again instead of "one station" (it is still grouped by its sender) */
    s.conv = !out && e->dst == M17L_DST_UNKNOWN ? 0u : m17la_conv_id(a, m17l_conv_peer(e));
    if (s.conv >= M17LA_CONV_FIRST) {
        char p[M17M_CALL_MAX + 1];
        uint32_t lr;
        uint8_t cf;
        if (m17m_conv_get(a->m, s.conv, p, &lr, &cf) != M17S_OK)
            TRY(m17m_conv_put(a->m, s.conv, call, 0, out ? 0 : M17LA_CONV_DIRECT));
    }
    s.text_len = (uint16_t)strlen(e->text);
    memcpy(s.text, e->text, s.text_len);
    TRY(m17m_msg_add(a->m, &s));
    a->local[a->n] = e->local, a->id[a->n] = s.id, a->state[a->n] = st, a->flags[a->n] = fl;
    a->n++;
    return M17S_OK;
}

static int save_conv_meta(m17la_t *a, const m17la_model_t *x)
{
    /* Everyone and unknown exist once; their favorite state follows the RAM model */
    uint8_t f = m17l_conv_fav_peer(x->st, M17L_CONV_BCAST) ? M17LA_CONV_FAV : 0u;
    TRY(m17m_conv_put(a->m, M17LA_CONV_EVERYONE, "ALL", 0, f));
    for (unsigned i = 0; i < M17L_CONV_FAV_PEERS; i++) {
        uint64_t p = x->st->fav_peer[i];
        if (p == 0 || p == M17L_CONV_BCAST)
            continue;
        char call[12];
        if (!call_of(p, call) || call[0] == '\0')
            continue;
        uint32_t id = m17la_conv_id(a, p);
        TRY(m17m_conv_put(a->m, id, call, 0, M17LA_CONV_FAV | M17LA_CONV_DIRECT));
    }
    return M17S_OK;
}

typedef struct {
    m17m_t *m;
    const m17la_model_t *x;
    uint32_t drop[16];
    uint8_t n;
} favclr_t;

/* conversations no longer favorite: clear the flag (the record stays, it holds the station's id) */
static int favclr_cb(void *ctx, const m17s_info_t *info)
{
    favclr_t *c = ctx;
    char p[M17M_CALL_MAX + 1];
    uint32_t lr;
    uint8_t fl;
    if (info->id >= M17LA_CONV_FIRST && m17m_conv_get(c->m, info->id, p, &lr, &fl) == M17S_OK &&
        (fl & M17LA_CONV_FAV) && !m17l_conv_fav_peer(c->x->st, addr_of(p)) && c->n < 16)
        c->drop[c->n++] = info->id;
    return 0;
}

int m17la_save(m17la_t *a, const m17la_model_t *x)
{
    if (a->unavailable || a->m == NULL)
        return M17S_ERR_IO;
    const m17l_msgr_t *g = x->msgr;
    /* deletions first: they free room for what follows */
    for (unsigned i = 0; i < a->n;) {
        if (!still_there(g, a->local[i])) {
            int r = a->id[i] != 0 ? m17m_msg_del(a->m, a->id[i]) : M17S_OK;
            a->writes++;
            if (r != M17S_OK && r != M17S_ERR_NOENT) {
                a->write_errors++;
                return r;
            }
            a->n--;
            a->local[i] = a->local[a->n], a->id[i] = a->id[a->n];
            a->state[i] = a->state[a->n], a->flags[i] = a->flags[a->n];
        } else {
            i++;
        }
    }
    /* oldest first, so stored ids grow with age */
    for (unsigned i = g->n_inbox; i-- > 0;) {
        int r = save_msg(a, x, &g->inbox[i], false);
        if (r != M17S_OK)
            return r;
    }
    for (unsigned i = g->n_sent; i-- > 0;) {
        int r = save_msg(a, x, &g->sent[i], true);
        if (r != M17S_OK)
            return r;
    }
    int r = save_conv_meta(a, x);
    if (r != M17S_OK)
        return r;
    favclr_t fc = { a->m, x, { 0 }, 0 };
    (void)m17s_iter(a->m->s, M17M_T_CONV, favclr_cb, &fc);
    for (unsigned i = 0; i < fc.n; i++) {
        char p[M17M_CALL_MAX + 1];
        uint32_t lr;
        uint8_t fl;
        if (m17m_conv_get(a->m, fc.drop[i], p, &lr, &fl) == M17S_OK)
            TRY(m17m_conv_put(a->m, fc.drop[i], p, lr, (uint8_t)(fl & ~M17LA_CONV_FAV)));
    }
    /* quick replies: text by stable id, then order, favorites and the selection as UI settings */
    uint8_t order[M17L_MSGR_QUICK], fav[M17L_MSGR_QUICK], nf = 0;
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++) {
        uint8_t id = g->quick_id[i];
        order[i] = id;
        if (id != 0) {
            TRY(m17m_quick_put(a->m, id, g->quick[i]));
            if (m17l_conv_qfav(x->st, id))
                fav[nf++] = id;
        }
    }
    /* quick replies deleted since: their records go (ids 1..99) */
    for (uint8_t id = 1; id <= 99; id++) {
        bool used = false;
        for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
            used |= g->quick_id[i] == id;
        if (!used) {
            char t[2];
            if (m17m_quick_get(a->m, id, t, sizeof t) != M17S_ERR_NOENT)
                TRY(m17m_quick_del(a->m, id));
        }
    }
    TRY(m17m_set_put(a->m, M17M_G_UI, M17LA_TAG_QORDER, order, (uint8_t)M17L_MSGR_QUICK));
    TRY(m17m_set_put(a->m, M17M_G_UI, M17LA_TAG_QFAV, fav, nf));
    TRY(m17m_set_u8(a->m, M17M_G_UI, M17LA_TAG_QSEL, x->quick_sel));
    TRY(m17m_set_u8(a->m, M17M_G_UI, M17LA_TAG_FILTER, x->st->filter));
    /* drafts: slot i + 1 */
    for (unsigned i = 0; i < M17M_DRAFTS; i++) {
        const m17la_draft_t *d = &x->drafts[i];
        char call[12];
        if (d->peer != 0 && d->text[0] != '\0' && call_of(d->peer, call))
            TRY(m17m_draft_put(a->m, (uint8_t)(i + 1u), call, d->text));
        else {
            char p[M17M_CALL_MAX + 1], t[2];
            if (m17m_draft_get(a->m, (uint8_t)(i + 1u), p, t, sizeof t) != M17S_ERR_NOENT)
                TRY(m17m_draft_del(a->m, (uint8_t)(i + 1u)));
        }
    }
    /* aliases: each station with an alias has a conversation record, which is how load finds it */
    for (unsigned i = 0; i < M17LA_ALIASES; i++) {
        const m17la_alias_t *al = &x->aliases[i];
        char call[12];
        if (al->addr == 0 || al->alias[0] == '\0' || !call_of(al->addr, call) || call[0] == '\0')
            continue;
        uint32_t id = m17la_conv_id(a, al->addr);
        char p[M17M_CALL_MAX + 1];
        uint32_t lr;
        uint8_t cf;
        if (m17m_conv_get(a->m, id, p, &lr, &cf) != M17S_OK)
            TRY(m17m_conv_put(a->m, id, call, 0, 0));
        TRY(m17m_alias_put(a->m, call, al->alias));
    }
    /* aliases the operator deleted: gone from the store too */
    for (uint32_t id = M17LA_CONV_FIRST, last = conv_max(a->m); id <= last; id++) {
        char p[M17M_CALL_MAX + 1], s[M17M_ALIAS_MAX + 1];
        uint32_t lr;
        uint8_t cf;
        if (m17m_conv_get(a->m, id, p, &lr, &cf) != M17S_OK || p[0] == '\0' ||
            m17m_alias_find(a->m, p, s, sizeof s) != M17S_OK)
            continue;
        bool keep = false;
        for (unsigned i = 0; i < M17LA_ALIASES; i++)
            keep |= x->aliases[i].addr != 0 && x->aliases[i].alias[0] != '\0' && x->aliases[i].addr == addr_of(p);
        if (!keep)
            TRY(m17m_alias_del(a->m, p));
    }
    return M17S_OK;
}

/* ---- load ---------------------------------------------------------------------------------------------------------- */

static void model_reset(m17la_model_t *x)
{
    m17l_msgr_t *g = x->msgr;
    g->n_inbox = g->n_sent = g->unread = 0;
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
        g->quick[i][0] = '\0', g->quick_id[i] = 0;
    g->quick_gen++;
    m17l_conv_state_init(x->st);
    memset(x->drafts, 0, sizeof x->drafts);
    memset(x->aliases, 0, sizeof x->aliases);
    x->quick_sel = 0;
}

static bool known_quick(const m17l_msgr_t *g, uint8_t id)
{
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
        if (g->quick_id[i] == id && id != 0)
            return true;
    return false;
}

/* a stored quick reply this build can hold whole (a longer one, from a build with longer slots, is not cut) */
static bool quick_fits(m17m_t *m, uint8_t id, char *t)
{
    return m17m_quick_get(m, id, t, M17M_QUICK_MAX + 1u) == M17S_OK && strlen(t) <= M17L_MSGR_QUICK_LEN &&
           m17l_conv_quick_check(t) == M17L_QT_OK;
}

int m17la_load(m17la_t *a, m17la_model_t *x, m17la_report_t *rep)
{
    memset(rep, 0, sizeof *rep);
    model_reset(x);
    a->n = 0;
    if (a->unavailable || a->m == NULL) {
        m17l_msgr_quick_defaults(x->msgr);    /* RAM only, as before Phase 18B: the built-in replies */
        rep->status = M17S_ERR_IO;
        return rep->status;
    }
    m17l_msgr_t *g = x->msgr;
    /* messages, newest first: the inbox and the sent list fill up to their sizes; older ones stay stored */
    uint32_t ids[32], before = 0;
    int n;
    while ((n = m17m_msg_list(a->m, before, ids, 32)) > 0) {
        for (int i = 0; i < n; i++) {
            before = ids[i];
            m17m_msg_t s;
            int r = m17m_msg_get(a->m, ids[i], &s);
            if (r == M17S_ERR_CORRUPT) {
                rep->msgs_skipped_corrupt++;
                continue;
            }
            if (r != M17S_OK || !m17m_utf8_valid(s.text, s.text_len)) {
                rep->msgs_skipped_invalid++;
                continue;
            }
            bool out = (s.flags & M17M_F_OUT) != 0;
            m17l_msg_t *e;
            if (out ? g->n_sent >= M17L_MSGR_SENT : g->n_inbox >= M17L_MSGR_INBOX) {
                rep->msgs_dropped_full++;
                continue;
            }
            e = out ? &g->sent[g->n_sent++] : &g->inbox[g->n_inbox++];
            memset(e, 0, sizeof *e);
            e->local = ++g->next_local;
            if (e->local == 0)
                e->local = ++g->next_local;
            e->peer = addr_of(s.peer);
            if (out && s.conv == M17LA_CONV_EVERYONE)
                e->peer = M17L_CONV_BCAST;
            size_t tl = s.text_len > M17L_MSGR_TEXT ? M17L_MSGR_TEXT : s.text_len;
            /* never split a character: back off continuation bytes */
            while (tl > 0 && tl < s.text_len && ((uint8_t)s.text[tl] & 0xC0u) == 0x80u)
                tl--;
            memcpy(e->text, s.text, tl);
            e->text[tl] = '\0';
            if (tl < s.text_len)
                e->flags |= M17L_MSG_F_CUT;
            if (s.flags & M17M_F_ACKREQ)
                e->flags |= M17L_MSG_F_ACKREQ;
            if (s.flags & M17M_F_CUT)
                e->flags |= M17L_MSG_F_CUT;
            if (out) {
                state_from_store(s.state, e, &rep->held);
            } else {
                e->state = M17L_MSG_DELIVERED;     /* as inbox_add files a received message */
                if (s.flags & M17M_F_UNREAD) {
                    e->flags |= M17L_MSG_F_UNREAD;
                    g->unread++;
                }
                if (s.conv == M17LA_CONV_EVERYONE) {
                    e->dst = M17L_DST_BCAST;
                    e->flags |= M17L_MSG_F_BCAST;
                } else if (s.conv == 0) {
                    e->dst = M17L_DST_UNKNOWN;  /* a record without a conversation: the destination was not kept */
                    rep->dst_not_recorded++;
                } else {
                    e->dst = M17L_DST_STATION;
                }
            }
            if (s.flags & M17M_F_FAVORITE)
                (void)m17l_conv_set_fav_msg(x->st, e->local, true);
            a->local[a->n] = e->local, a->id[a->n] = s.id;
            a->state[a->n] = s.state;  /* as stored: a HELD record differs from FAILED, so the next save rewrites it */
            a->flags[a->n] = s.flags;
            a->n++;
            rep->msgs_loaded++;
        }
        if (n < 32)
            break;
    }
    /* conversation favorites */
    {
        uint8_t f = 0;
        char p[M17M_CALL_MAX + 1];
        uint32_t lr;
        if (m17m_conv_get(a->m, M17LA_CONV_EVERYONE, p, &lr, &f) == M17S_OK && (f & M17LA_CONV_FAV))
            (void)m17l_conv_set_fav_peer(x->st, M17L_CONV_BCAST, true);
        for (uint32_t id = M17LA_CONV_FIRST, last = conv_max(a->m); id <= last; id++) {
            if (m17m_conv_get(a->m, id, p, &lr, &f) == M17S_OK && (f & M17LA_CONV_FAV) && addr_of(p) != 0)
                (void)m17l_conv_set_fav_peer(x->st, addr_of(p), true);
        }
    }
    /* quick replies in the stored order; ids not in the order (an interrupted save) fill the free slots */
    uint8_t order[32], len = 0;
    if (m17m_set_get(a->m, M17M_G_UI, M17LA_TAG_QORDER, order, sizeof order, &len) != M17S_OK)
        len = 0;
    unsigned slot = 0;
    for (unsigned i = 0; i < len && slot < M17L_MSGR_QUICK; i++) {
        uint8_t id = order[i];
        if (id == 0 || id > 99 || known_quick(g, id))
            continue;
        char t[M17M_QUICK_MAX + 1];
        if (!quick_fits(a->m, id, t))
            continue;
        memcpy(g->quick[slot], t, strlen(t) + 1u);
        g->quick_id[slot++] = id;
    }
    for (uint8_t id = 1; id <= 99 && slot < M17L_MSGR_QUICK; id++) {
        if (known_quick(g, id))
            continue;
        char t[M17M_QUICK_MAX + 1];
        if (quick_fits(a->m, id, t)) {
            memcpy(g->quick[slot], t, strlen(t) + 1u);
            g->quick_id[slot++] = id;
        }
    }
    rep->quick = (uint16_t)slot;
    if (slot == 0 && len == 0)
        m17l_msgr_quick_defaults(g);    /* nothing stored yet: the built-in replies, as on a new radio */
    g->quick_gen++;
    uint8_t qf[32], nf = 0;
    if (m17m_set_get(a->m, M17M_G_UI, M17LA_TAG_QFAV, qf, sizeof qf, &nf) == M17S_OK)
        for (unsigned i = 0; i < nf; i++)
            if (known_quick(g, qf[i]))
                (void)m17l_conv_set_qfav(x->st, qf[i], true);
    uint8_t sel = m17m_get_u8(a->m, M17M_G_UI, M17LA_TAG_QSEL, 0);
    x->quick_sel = known_quick(g, sel) ? sel : 0;
    uint8_t filt = m17m_get_u8(a->m, M17M_G_UI, M17LA_TAG_FILTER, M17L_CF_ALL);
    x->st->filter = filt < M17L_CF_COUNT ? filt : (uint8_t)M17L_CF_ALL;
    /* drafts */
    for (unsigned i = 0; i < M17M_DRAFTS; i++) {
        char p[M17M_CALL_MAX + 1];
        char t[M17M_TEXT_MAX + 1];
        if (m17m_draft_get(a->m, (uint8_t)(i + 1u), p, t, sizeof t) != M17S_OK)
            continue;
        uint64_t peer = strcmp(p, "ALL") == 0 ? M17L_CONV_BCAST : addr_of(p);
        if (peer == 0 || !m17m_utf8_valid(t, (uint32_t)strlen(t)))
            continue;
        x->drafts[i].peer = peer;
        size_t tl = strlen(t) > M17LA_DRAFT_TEXT ? M17LA_DRAFT_TEXT : strlen(t);
        while (tl > 0 && t[tl] != '\0' && ((uint8_t)t[tl] & 0xC0u) == 0x80u)
            tl--;
        memcpy(x->drafts[i].text, t, tl);
        x->drafts[i].text[tl] = '\0';
        rep->drafts++;
    }
    /* aliases: one per conversation station */
    unsigned na = 0;
    for (uint32_t id = M17LA_CONV_FIRST, last = conv_max(a->m); id <= last && na < M17LA_ALIASES; id++) {
        char p[M17M_CALL_MAX + 1], s[M17M_ALIAS_MAX + 1];
        uint32_t lr;
        uint8_t f;
        if (m17m_conv_get(a->m, id, p, &lr, &f) != M17S_OK || p[0] == '\0')
            continue;
        if (m17m_alias_find(a->m, p, s, sizeof s) == M17S_OK) {
            x->aliases[na].addr = addr_of(p);
            snprintf(x->aliases[na].alias, sizeof x->aliases[na].alias, "%s", s);
            na++;
        }
    }
    rep->aliases = (uint16_t)na;
    rep->status = M17S_OK;
    return M17S_OK;
}
