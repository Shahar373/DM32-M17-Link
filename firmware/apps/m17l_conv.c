/* SPDX-License-Identifier: MIT */
/* M17Link messenger view model (Phase 19A). See m17l_conv.h and docs/phase19a/MESSENGER_ARCHITECTURE.md */
#include "m17l_conv.h"

#include <string.h>

#include "m17l_apps.h"

/* ---- references -------------------------------------------------------------------------------------------------- */
const m17l_msg_t *m17l_conv_msg(const m17l_msgr_t *m, uint8_t ref)
{
    if (m == NULL || ref == 0xFFu)
        return NULL;
    return (ref & M17L_CONV_OUT) ? m17l_msgr_sent_at(m, ref & 0x7Fu) : m17l_msgr_inbox_at(m, ref);
}

uint8_t m17l_conv_ref(const m17l_msgr_t *m, uint32_t local)
{
    if (m == NULL || local == 0)
        return 0xFFu;
    for (unsigned i = 0; i < m->n_inbox; i++)
        if (m->inbox[i].local == local)
            return (uint8_t)i;
    for (unsigned i = 0; i < m->n_sent; i++)
        if (m->sent[i].local == local)
            return (uint8_t)(M17L_CONV_OUT | i);
    return 0xFFu;
}

/* The k-th message of inbox + Sent as a reference */
static uint8_t ref_at(const m17l_msgr_t *m, unsigned k)
{
    return k < m->n_inbox ? (uint8_t)k : (uint8_t)(M17L_CONV_OUT | (k - m->n_inbox));
}

bool m17l_conv_newer(const m17l_msg_t *a, const m17l_msg_t *b)
{
    /* a message without a stamp is older than any with one */
    if (!m17l_conv_time_known(a) || !m17l_conv_time_known(b))
        return m17l_conv_time_known(a) && !m17l_conv_time_known(b);
    return (int32_t)(a->at_ms - b->at_ms) > 0;
}

/* ---- delivery states ---------------------------------------------------------------------------------------------- */
m17l_ds_info_t m17l_conv_ds(const m17l_msg_t *msg, bool out, uint32_t now_ms, bool radio_tx, uint32_t receipt_wait_ms)
{
    m17l_ds_info_t r = { M17L_DS_INCOMING, M17L_DSW_NONE };
    if (msg == NULL || !out)
        return r;
    switch (msg->state) {
    case M17L_MSG_QUEUED:
        r.state = M17L_DS_QUEUED;
        r.why = M17L_DSW_WAIT_PTT;
        break;
    case M17L_MSG_SENDING:
        /* handed to the radio: it listens for a clear channel (CSMA) first; only an active transmission is TX */
        r.state = radio_tx ? M17L_DS_TRANSMITTING : M17L_DS_QUEUED;
        r.why = radio_tx ? M17L_DSW_NONE : M17L_DSW_WAIT_CHANNEL;
        break;
    case M17L_MSG_SENT:
        r.state = M17L_DS_SENT;
        if (msg->flags & M17L_MSG_F_ACKREQ) {
            bool late = !m17l_conv_time_known(msg) || (uint32_t)(now_ms - msg->at_ms) >= receipt_wait_ms;
            if (late) {
                r.state = M17L_DS_UNCERTAIN;
                r.why = M17L_DSW_RECEIPT_LATE;
            } else {
                r.why = M17L_DSW_AWAIT_RECEIPT;
            }
        } else if (msg->peer == M17L_CONV_BCAST) {
            r.why = M17L_DSW_BROADCAST;
        } else if (msg->flags & M17L_MSG_F_LONG) {
            r.why = M17L_DSW_LONG_SMS;
        } else {
            r.why = M17L_DSW_NO_RECEIPT_ASKED;
        }
        break;
    case M17L_MSG_DELIVERED:
        r.state = M17L_DS_DELIVERED;
        break;
    case M17L_MSG_FAILED:
    default:
        if (msg->why == M17L_WHY_NO_RESULT) {
            /* "no result in 15 s": nobody knows whether it went out, so it is not called failed */
            r.state = M17L_DS_UNCERTAIN;
            r.why = M17L_DSW_NO_RESULT;
        } else if (msg->why == M17L_WHY_NONE && !m17l_conv_time_known(msg)) {
            /* loaded from a saved image: SENDING and QUEUED are saved as FAILED and the reason is RAM only */
            r.state = M17L_DS_UNCERTAIN;
            r.why = M17L_DSW_RESTART;
        } else {
            r.state = M17L_DS_FAILED;
            r.why = M17L_DSW_RADIO;
        }
        break;
    }
    return r;
}

const char *m17l_ds_name(uint8_t ds)
{
    static const char *const n[M17L_DS_COUNT] = {
        "INCOMING", "DRAFT", "QUEUED", "TRANSMITTING", "SENT", "DELIVERED", "FAILED", "UNCERTAIN", "CANCELLED",
    };
    return ds < M17L_DS_COUNT ? n[ds] : "?";
}

const char *m17l_dsw_name(uint8_t why)
{
    static const char *const n[M17L_DSW_COUNT] = {
        "none", "wait_ptt", "wait_channel", "await_receipt", "no_receipt_asked", "broadcast", "long_sms",
        "receipt_late", "no_result", "restart", "radio",
    };
    return why < M17L_DSW_COUNT ? n[why] : "?";
}

/* ---- local state -------------------------------------------------------------------------------------------------- */
void m17l_conv_state_init(m17l_conv_state_t *st)
{
    memset(st, 0, sizeof *st);
}

const char *m17l_conv_filter_name(uint8_t f)
{
    static const char *const n[M17L_CF_COUNT] = { "all", "unread", "failed", "favorite" };
    return f < M17L_CF_COUNT ? n[f] : "?";
}

bool m17l_conv_fav_msg(const m17l_conv_state_t *st, uint32_t local)
{
    for (unsigned i = 0; st != NULL && local != 0 && i < M17L_CONV_FAV_MSGS; i++)
        if (st->fav_msg[i] == local)
            return true;
    return false;
}

bool m17l_conv_set_fav_msg(m17l_conv_state_t *st, uint32_t local, bool on)
{
    if (st == NULL || local == 0)
        return false;
    int free_at = -1;
    for (unsigned i = 0; i < M17L_CONV_FAV_MSGS; i++) {
        if (st->fav_msg[i] == local) {
            if (!on) {
                st->fav_msg[i] = 0;
                st->gen++;
            }
            return true;
        }
        if (st->fav_msg[i] == 0 && free_at < 0)
            free_at = (int)i;
    }
    if (!on)
        return true;
    if (free_at < 0)
        return false;
    st->fav_msg[free_at] = local;
    st->gen++;
    return true;
}

bool m17l_conv_fav_peer(const m17l_conv_state_t *st, uint64_t peer)
{
    for (unsigned i = 0; st != NULL && peer != 0 && i < M17L_CONV_FAV_PEERS; i++)
        if (st->fav_peer[i] == peer)
            return true;
    return false;
}

bool m17l_conv_set_fav_peer(m17l_conv_state_t *st, uint64_t peer, bool on)
{
    if (st == NULL || peer == 0)
        return false;
    int free_at = -1;
    for (unsigned i = 0; i < M17L_CONV_FAV_PEERS; i++) {
        if (st->fav_peer[i] == peer) {
            if (!on) {
                st->fav_peer[i] = 0;
                st->gen++;
            }
            return true;
        }
        if (st->fav_peer[i] == 0 && free_at < 0)
            free_at = (int)i;
    }
    if (!on)
        return true;
    if (free_at < 0)
        return false;
    st->fav_peer[free_at] = peer;
    st->gen++;
    return true;
}

bool m17l_conv_qfav(const m17l_conv_state_t *st, uint8_t quick_id)
{
    for (unsigned i = 0; st != NULL && quick_id != 0 && i < M17L_MSGR_QUICK; i++)
        if (st->qfav[i] == quick_id)
            return true;
    return false;
}

bool m17l_conv_set_qfav(m17l_conv_state_t *st, uint8_t quick_id, bool on)
{
    if (st == NULL || quick_id == 0 || quick_id > 99u)
        return false;
    int free_at = -1;
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++) {
        if (st->qfav[i] == quick_id) {
            if (!on) {
                st->qfav[i] = 0;
                st->gen++;
            }
            return true;
        }
        if (st->qfav[i] == 0 && free_at < 0)
            free_at = (int)i;
    }
    if (!on)
        return true;
    if (free_at < 0)
        return false;
    st->qfav[free_at] = quick_id;
    st->gen++;
    return true;
}

unsigned m17l_conv_prune(m17l_conv_state_t *st, const m17l_msgr_t *m)
{
    unsigned n = 0;
    if (st == NULL || m == NULL)
        return 0;
    for (unsigned i = 0; i < M17L_CONV_FAV_MSGS; i++)
        if (st->fav_msg[i] != 0 && m17l_conv_ref(m, st->fav_msg[i]) == 0xFFu) {
            st->fav_msg[i] = 0;
            n++;
        }
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++) {
        if (st->qfav[i] == 0)
            continue;
        bool there = false;
        for (unsigned k = 0; k < M17L_MSGR_QUICK && !there; k++)
            there = m17l_msgr_quick_id(m, k) == st->qfav[i];
        if (!there) {
            st->qfav[i] = 0;
            n++;
        }
    }
    if (n > 0)
        st->gen++;
    return n;
}

/* ---- conversations ------------------------------------------------------------------------------------------------- */
void m17l_conv_summary(const m17l_msgr_t *m, const m17l_conv_state_t *st, uint64_t peer, uint64_t draft_peer,
                       uint32_t now_ms, m17l_conv_sum_t *out)
{
    memset(out, 0, sizeof *out);
    out->peer = peer;
    out->last = 0xFFu;
    out->fav = m17l_conv_fav_peer(st, peer);
    out->draft = draft_peer != 0 && draft_peer == peer;
    if (m == NULL)
        return;
    for (unsigned k = 0; k < (unsigned)m->n_inbox + m->n_sent; k++) {
        uint8_t r = ref_at(m, k);
        const m17l_msg_t *e = m17l_conv_msg(m, r);
        if (e == NULL || e->peer != peer)
            continue;
        out->total++;
        if (!m17l_conv_ref_out(r) && (e->flags & M17L_MSG_F_UNREAD))
            out->unread++;
        if (m17l_conv_fav_msg(st, e->local))
            out->fav_msgs++;
        if (m17l_conv_ref_out(r)) {
            m17l_ds_info_t ds = m17l_conv_ds(e, true, now_ms, false, M17L_CONV_RECEIPT_WAIT_MS);
            out->failed += ds.state == M17L_DS_FAILED;
            out->uncertain += ds.state == M17L_DS_UNCERTAIN;
        }
        if (out->last == 0xFFu || m17l_conv_newer(e, m17l_conv_msg(m, out->last)))
            out->last = r;
    }
}

static bool passes(const m17l_msgr_t *m, const m17l_conv_state_t *st, uint8_t filter, uint64_t peer,
                   uint64_t draft_peer, uint32_t now_ms)
{
    if (filter == M17L_CF_ALL)
        return true;
    m17l_conv_sum_t s;
    m17l_conv_summary(m, st, peer, draft_peer, now_ms, &s);
    switch (filter) {
    case M17L_CF_UNREAD: return s.unread > 0;
    case M17L_CF_FAILED: return s.failed > 0;
    case M17L_CF_FAVORITE: return s.fav || s.fav_msgs > 0;
    default: return true;
    }
}

uint64_t m17l_conv_row_peer(const m17l_msgr_t *m, uint8_t row, uint64_t draft_peer)
{
    const m17l_msg_t *e = m17l_conv_msg(m, row);
    return e != NULL ? e->peer : draft_peer;
}

/* row a sorts before row b: favorites first, then newer first; the draft-only row counts as the newest */
static bool before(const m17l_msgr_t *m, const m17l_conv_state_t *st, uint8_t a, uint8_t b, uint64_t draft_peer)
{
    bool fa = m17l_conv_fav_peer(st, m17l_conv_row_peer(m, a, draft_peer));
    bool fb = m17l_conv_fav_peer(st, m17l_conv_row_peer(m, b, draft_peer));
    if (fa != fb)
        return fa;
    const m17l_msg_t *ea = m17l_conv_msg(m, a), *eb = m17l_conv_msg(m, b);
    if (ea == NULL || eb == NULL)
        return ea == NULL && eb != NULL;
    return m17l_conv_newer(ea, eb);
}

uint8_t m17l_conv_list(const m17l_msgr_t *m, const m17l_conv_state_t *st, uint8_t filter, uint64_t draft_peer,
                       uint32_t now_ms, uint8_t rows[M17L_CONV_ROWS])
{
    uint8_t n = 0;
    if (m == NULL)
        return 0;
    bool draft_seen = draft_peer == 0;
    for (unsigned k = 0; k < (unsigned)m->n_inbox + m->n_sent; k++) {
        uint8_t r = ref_at(m, k);
        const m17l_msg_t *e = m17l_conv_msg(m, r);
        if (e == NULL || e->peer == 0)
            continue;
        if (e->peer == draft_peer)
            draft_seen = true;
        unsigned j = 0;
        while (j < n && m17l_conv_msg(m, rows[j])->peer != e->peer)
            j++;
        if (j == n)
            rows[n++] = r;
        else if (m17l_conv_newer(e, m17l_conv_msg(m, rows[j])))
            rows[j] = r;
    }
    /* a draft to a station with no message yet: a conversation of its own (there is room: it is one row more than
     * the stations of the messages, which are at most M17L_CONV_ROWS - 1 when a draft exists without a message) */
    if (!draft_seen && n < M17L_CONV_ROWS)
        rows[n++] = 0xFFu;
    /* the filter */
    uint8_t kept = 0;
    for (unsigned i = 0; i < n; i++)
        if (passes(m, st, filter, m17l_conv_row_peer(m, rows[i], draft_peer), draft_peer, now_ms))
            rows[kept++] = rows[i];
    n = kept;
    /* favorites first, newest first (insertion sort: at most M17L_CONV_ROWS rows) */
    for (unsigned i = 1; i < n; i++)
        for (unsigned j = i; j > 0 && before(m, st, rows[j], rows[j - 1], draft_peer); j--) {
            uint8_t t = rows[j];
            rows[j] = rows[j - 1];
            rows[j - 1] = t;
        }
    return n;
}

uint8_t m17l_conv_thread(const m17l_msgr_t *m, uint64_t peer, uint8_t rows[M17L_CONV_ROWS])
{
    uint8_t n = 0;
    if (m == NULL)
        return 0;
    for (unsigned k = 0; k < (unsigned)m->n_inbox + m->n_sent; k++) {
        uint8_t r = ref_at(m, k);
        const m17l_msg_t *e = m17l_conv_msg(m, r);
        if (e != NULL && e->peer == peer)
            rows[n++] = r;
    }
    /* oldest first; equal stamps keep the store's order reversed (the store is newest first) */
    for (unsigned i = 1; i < n; i++)
        for (unsigned j = i; j > 0 && m17l_conv_newer(m17l_conv_msg(m, rows[j - 1]), m17l_conv_msg(m, rows[j])); j--) {
            uint8_t t = rows[j];
            rows[j] = rows[j - 1];
            rows[j - 1] = t;
        }
    return n;
}

/* ---- management --------------------------------------------------------------------------------------------------- */
unsigned m17l_conv_mark_read(m17l_msgr_t *m, uint64_t peer)
{
    unsigned n = 0;
    for (unsigned i = 0; m != NULL && i < m->n_inbox; i++)
        if (m->inbox[i].peer == peer && (m->inbox[i].flags & M17L_MSG_F_UNREAD))
            n += m17l_msgr_mark_read(m, m->inbox[i].local);
    return n;
}

bool m17l_conv_delete_msg(m17l_msgr_t *m, m17l_conv_state_t *st, uint32_t local)
{
    if (m == NULL || !m17l_msgr_delete(m, local))
        return false;
    (void)m17l_conv_set_fav_msg(st, local, false);
    return true;
}

unsigned m17l_conv_delete(m17l_msgr_t *m, m17l_conv_state_t *st, uint64_t peer, bool keep_fav)
{
    unsigned n = 0;
    if (m == NULL || peer == 0)
        return 0;
    /* one at a time from the end: a delete moves the entries after it */
    for (unsigned i = m->n_inbox; i-- > 0;)
        if (m->inbox[i].peer == peer)
            n += m17l_conv_delete_msg(m, st, m->inbox[i].local);
    for (unsigned i = m->n_sent; i-- > 0;)
        if (m->sent[i].peer == peer)
            n += m17l_conv_delete_msg(m, st, m->sent[i].local);
    if (!keep_fav)
        (void)m17l_conv_set_fav_peer(st, peer, false);
    return n;
}

static bool clearable(const m17l_msg_t *e, const m17l_conv_state_t *st)
{
    return !(e->flags & M17L_MSG_F_UNREAD) && !m17l_conv_fav_msg(st, e->local);
}

unsigned m17l_conv_clear_read_count(const m17l_msgr_t *m, const m17l_conv_state_t *st)
{
    unsigned n = 0;
    for (unsigned i = 0; m != NULL && i < m->n_inbox; i++)
        n += clearable(&m->inbox[i], st);
    return n;
}

unsigned m17l_conv_clear_read(m17l_msgr_t *m, m17l_conv_state_t *st)
{
    unsigned n = 0;
    for (unsigned i = m != NULL ? m->n_inbox : 0; i-- > 0;)
        if (clearable(&m->inbox[i], st))
            n += m17l_conv_delete_msg(m, st, m->inbox[i].local);
    return n;
}

/* ---- search ------------------------------------------------------------------------------------------------------- */
static char fold(char c) { return c >= 'A' && c <= 'Z' ? (char)(c - 'A' + 'a') : c; }

static bool contains(const char *hay, const char *needle)
{
    if (hay == NULL)
        return false;
    size_t nl = strlen(needle);
    for (; *hay; hay++) {
        size_t i = 0;
        while (i < nl && hay[i] && fold(hay[i]) == fold(needle[i]))
            i++;
        if (i == nl)
            return true;
    }
    return false;
}

bool m17l_conv_match(const m17l_msg_t *msg, const char *query, const char *name)
{
    if (msg == NULL || query == NULL || query[0] == '\0')
        return false;
    char call[12];
    m17l_addr_text(msg->peer, call);
    return contains(msg->text, query) || contains(call, query) || (name != NULL && contains(name, query));
}

uint8_t m17l_conv_search(const m17l_msgr_t *m, const char *query, m17l_conv_name_fn name, void *ctx,
                         uint8_t rows[M17L_CONV_ROWS])
{
    uint8_t n = 0;
    if (m == NULL || query == NULL || query[0] == '\0')
        return 0;
    char nm[32];
    for (unsigned k = 0; k < (unsigned)m->n_inbox + m->n_sent; k++) {
        uint8_t r = ref_at(m, k);
        const m17l_msg_t *e = m17l_conv_msg(m, r);
        bool has = name != NULL && name(ctx, e->peer, nm, sizeof nm);
        if (m17l_conv_match(e, query, has ? nm : NULL))
            rows[n++] = r;
    }
    for (unsigned i = 1; i < n; i++)
        for (unsigned j = i; j > 0 && m17l_conv_newer(m17l_conv_msg(m, rows[j]), m17l_conv_msg(m, rows[j - 1])); j--) {
            uint8_t t = rows[j];
            rows[j] = rows[j - 1];
            rows[j - 1] = t;
        }
    return n;
}

/* ---- quick replies ------------------------------------------------------------------------------------------------ */
uint8_t m17l_conv_quick_order(const m17l_msgr_t *m, const m17l_conv_state_t *st, uint8_t order[M17L_MSGR_QUICK])
{
    uint8_t n = 0;
    for (unsigned pass = 0; m != NULL && pass < 2; pass++)
        for (unsigned i = 0; i < M17L_MSGR_QUICK; i++) {
            uint8_t id = m17l_msgr_quick_id(m, i);
            if (id != 0 && m17l_conv_qfav(st, id) == (pass == 0))
                order[n++] = (uint8_t)i;
        }
    return n;
}

int m17l_conv_quick_free(const m17l_msgr_t *m)
{
    for (unsigned i = 0; m != NULL && i < M17L_MSGR_QUICK; i++)
        if (m17l_msgr_quick_id(m, i) == 0)
            return (int)i;
    return -1;
}

unsigned m17l_conv_quick_used(const m17l_msgr_t *m)
{
    unsigned n = 0;
    for (unsigned i = 0; m != NULL && i < M17L_MSGR_QUICK; i++)
        n += m17l_msgr_quick_id(m, i) != 0;
    return n;
}

int m17l_conv_quick_add(m17l_msgr_t *m, const char *utf8)
{
    int at = m17l_conv_quick_free(m);
    if (at < 0 || utf8 == NULL || utf8[0] == '\0' || !m17l_msgr_set_quick(m, (unsigned)at, utf8))
        return -1;
    return at;
}

bool m17l_conv_quick_delete(m17l_msgr_t *m, m17l_conv_state_t *st, unsigned i)
{
    uint8_t id = m17l_msgr_quick_id(m, i);
    if (id == 0 || !m17l_msgr_quick_delete(m, i))
        return false;
    (void)m17l_conv_set_qfav(st, id, false);
    return true;
}

/* ---- persistence image ------------------------------------------------------------------------------------------- */
#define IMG_MAGIC "M17C"
#define IMG_VERSION 1u

size_t m17l_conv_state_save(const m17l_conv_state_t *st, uint8_t *out, size_t cap)
{
    size_t need = 12u + 4u * M17L_CONV_FAV_MSGS + 6u * M17L_CONV_FAV_PEERS + M17L_MSGR_QUICK + 1u + 4u;
    if (st == NULL || out == NULL || cap < need)
        return 0;
    size_t at = 0;
    memcpy(out, IMG_MAGIC, 4);
    at = 4;
    out[at++] = IMG_VERSION;
    out[at++] = (uint8_t)M17L_CONV_FAV_MSGS;
    out[at++] = (uint8_t)M17L_CONV_FAV_PEERS;
    out[at++] = (uint8_t)M17L_MSGR_QUICK;
    out[at++] = (uint8_t)(need >> 8);
    out[at++] = (uint8_t)need;
    out[at++] = 0;
    out[at++] = 0;
    for (unsigned i = 0; i < M17L_CONV_FAV_MSGS; i++)
        for (int s = 24; s >= 0; s -= 8)
            out[at++] = (uint8_t)(st->fav_msg[i] >> s);
    for (unsigned i = 0; i < M17L_CONV_FAV_PEERS; i++)
        for (int s = 40; s >= 0; s -= 8)
            out[at++] = (uint8_t)(st->fav_peer[i] >> s);
    memcpy(out + at, st->qfav, M17L_MSGR_QUICK);
    at += M17L_MSGR_QUICK;
    out[at++] = st->filter;
    uint32_t crc = m17l_crc32(out, at);
    for (int s = 24; s >= 0; s -= 8)
        out[at++] = (uint8_t)(crc >> s);
    return at;
}

bool m17l_conv_state_load(m17l_conv_state_t *st, const uint8_t *in, size_t len)
{
    size_t need = 12u + 4u * M17L_CONV_FAV_MSGS + 6u * M17L_CONV_FAV_PEERS + M17L_MSGR_QUICK + 1u + 4u;
    if (st == NULL || in == NULL || len != need || memcmp(in, IMG_MAGIC, 4) != 0 || in[4] != IMG_VERSION ||
        in[5] != M17L_CONV_FAV_MSGS || in[6] != M17L_CONV_FAV_PEERS || in[7] != M17L_MSGR_QUICK ||
        (size_t)((in[8] << 8) | in[9]) != need)
        return false;
    uint32_t crc = ((uint32_t)in[len - 4] << 24) | ((uint32_t)in[len - 3] << 16) | ((uint32_t)in[len - 2] << 8) |
                   in[len - 1];
    if (crc != m17l_crc32(in, len - 4))
        return false;
    m17l_conv_state_t t;
    memset(&t, 0, sizeof t);
    size_t at = 12;
    for (unsigned i = 0; i < M17L_CONV_FAV_MSGS; i++, at += 4)
        t.fav_msg[i] = ((uint32_t)in[at] << 24) | ((uint32_t)in[at + 1] << 16) | ((uint32_t)in[at + 2] << 8) | in[at + 3];
    for (unsigned i = 0; i < M17L_CONV_FAV_PEERS; i++, at += 6) {
        uint64_t p = 0;
        for (unsigned b = 0; b < 6; b++)
            p = (p << 8) | in[at + b];
        t.fav_peer[i] = p;
    }
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++, at++) {
        if (in[at] > 99u)
            return false;
        t.qfav[i] = in[at];
    }
    t.filter = in[at] < M17L_CF_COUNT ? in[at] : (uint8_t)M17L_CF_ALL;
    t.gen = (uint8_t)(st->gen + 1u);
    *st = t;
    return true;
}

static bool mem_read(void *ctx, uint8_t rec, uint8_t *buf, size_t cap, size_t *len)
{
    m17l_conv_memstore_t *ms = (m17l_conv_memstore_t *)ctx;
    if (rec != M17L_STORE_REC_CONV || ms->conv_len == 0 || cap < ms->conv_len)
        return false;
    memcpy(buf, ms->conv, ms->conv_len);
    *len = ms->conv_len;
    return true;
}

static bool mem_write(void *ctx, uint8_t rec, const uint8_t *buf, size_t len)
{
    m17l_conv_memstore_t *ms = (m17l_conv_memstore_t *)ctx;
    if (rec != M17L_STORE_REC_CONV || len > sizeof ms->conv)
        return false;
    memcpy(ms->conv, buf, len);
    ms->conv_len = len;
    ms->writes++;
    return true;
}

void m17l_conv_memstore_init(m17l_conv_memstore_t *ms, m17l_conv_store_t *ops)
{
    memset(ms, 0, sizeof *ms);
    ops->read = mem_read;
    ops->write = mem_write;
    ops->ctx = ms;
}

bool m17l_conv_state_store(const m17l_conv_state_t *st, const m17l_conv_store_t *ops)
{
    uint8_t img[M17L_CONV_IMG_MAX];
    size_t n = m17l_conv_state_save(st, img, sizeof img);
    return n > 0 && ops != NULL && ops->write != NULL && ops->write(ops->ctx, M17L_STORE_REC_CONV, img, n);
}

bool m17l_conv_state_restore(m17l_conv_state_t *st, const m17l_conv_store_t *ops)
{
    uint8_t img[M17L_CONV_IMG_MAX];
    size_t n = 0;
    return ops != NULL && ops->read != NULL && ops->read(ops->ctx, M17L_STORE_REC_CONV, img, sizeof img, &n) &&
           m17l_conv_state_load(st, img, n);
}
