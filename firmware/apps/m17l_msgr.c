/* SPDX-License-Identifier: MIT */
/* M17Link Radio Messenger core (m17l_msgr.h) */
#include "m17l_msgr.h"

#include <stdio.h>
#include <string.h>

#define BROADCAST 0xFFFFFFFFFFFFull

static uint32_t now(const m17l_msgr_t *m)
{
    return m->ops.now_ms != NULL ? m->ops.now_ms(m->ops.ctx) : 0;
}

static uint64_t own(const m17l_msgr_t *m)
{
    return m->ops.own != NULL ? m->ops.own(m->ops.ctx) : 0;
}

static const char *const default_quick[] = {
    "QSL", "On my way", "Call me", "OK", "Standing by", "QRT for now", "Where are you?", "Test, please reply",
};
#define DEFAULT_QUICK (sizeof default_quick / sizeof default_quick[0])

static bool text_fits(const char *t, size_t max);

/* The default quick replies, ids 1..8 in order; slots past the defaults (M17L_MSGR_QUICK > 8) stay empty */
void m17l_msgr_quick_defaults(m17l_msgr_t *m)
{
    memset(m->quick, 0, sizeof m->quick);
    memset(m->quick_id, 0, sizeof m->quick_id);
    for (unsigned i = 0; i < M17L_MSGR_QUICK && i < DEFAULT_QUICK; i++)
        if (text_fits(default_quick[i], M17L_MSGR_QUICK_LEN)) {
            strcpy(m->quick[i], default_quick[i]);
            m->quick_id[i] = (uint8_t)(i + 1u);
        }
    m->quick_gen++;
}

void m17l_msgr_init(m17l_msgr_t *m, const m17l_msgr_ops_t *ops, m17l_vd_tx_t *vtx)
{
    memset(m, 0, sizeof *m);
    if (ops != NULL)
        m->ops = *ops;
    m->vtx = vtx;
    if (vtx != NULL)
        m->vtx_sent_seen = vtx->msgs_sent;
    m17l_vd_rx_init(&m->rx);
    m->set.ask_receipt = true;
    m->set.via = M17L_VIA_PACKET;
    m->next_local = 1;
    m->next_wire = 1;
    m17l_msgr_quick_defaults(m);
}

const char *m17l_state_name(uint8_t state)
{
    static const char *const names[] = { "queued", "sending", "sent", "delivered", "failed" };
    return state <= M17L_MSG_FAILED ? names[state] : "?";
}

/* 1..max bytes of strict UTF-8 */
static bool text_fits(const char *t, size_t max)
{
    size_t n = t != NULL ? strlen(t) : 0;
    return n >= 1 && n <= max && m17l_utf8_ok((const uint8_t *)t, n);
}

/* what the store keeps: M17L_MSGR_TEXT bytes (80, the VD limit, unless CONFIG_M17LINK_MSG_LONG) */
static bool utf8_text_ok(const char *t)
{
    return text_fits(t, M17L_MSGR_TEXT);
}

/* The longest prefix of t (n bytes) that is at most max bytes of valid UTF-8 ending on a character boundary */
static size_t utf8_prefix(const char *t, size_t n, size_t max)
{
    if (n > max)
        n = max;
    while (n > 0 && !m17l_utf8_ok((const uint8_t *)t, n))
        n--;
    return n;
}

/* ---- lists ------------------------------------------------------------------------------------------------------- */
static m17l_msg_t *list_push(m17l_msg_t *list, uint8_t *n, unsigned cap, uint32_t *evicted)
{
    if (*n == cap) {
        (*evicted)++;
        (*n)--;
    }
    memmove(list + 1, list, (size_t)*n * sizeof *list);
    (*n)++;
    memset(list, 0, sizeof *list);
    return list;
}

static m17l_msg_t *find_in(m17l_msg_t *list, uint8_t n, uint32_t local)
{
    for (unsigned i = 0; i < n; i++)
        if (list[i].local == local)
            return &list[i];
    return NULL;
}

const m17l_msg_t *m17l_msgr_inbox_at(const m17l_msgr_t *m, unsigned i)
{
    return i < m->n_inbox ? &m->inbox[i] : NULL;
}

const m17l_msg_t *m17l_msgr_sent_at(const m17l_msgr_t *m, unsigned i)
{
    return i < m->n_sent ? &m->sent[i] : NULL;
}

const m17l_msg_t *m17l_msgr_find(const m17l_msgr_t *m, uint32_t local)
{
    m17l_msgr_t *mm = (m17l_msgr_t *)m;
    const m17l_msg_t *e = find_in(mm->inbox, mm->n_inbox, local);
    return e != NULL ? e : find_in(mm->sent, mm->n_sent, local);
}

static void recount(m17l_msgr_t *m)
{
    m->unread = 0;
    for (unsigned i = 0; i < m->n_inbox; i++)
        if (m->inbox[i].flags & M17L_MSG_F_UNREAD)
            m->unread++;
}

bool m17l_msgr_mark_read(m17l_msgr_t *m, uint32_t local)
{
    m17l_msg_t *e = find_in(m->inbox, m->n_inbox, local);
    if (e == NULL)
        return false;
    e->flags &= (uint8_t)~M17L_MSG_F_UNREAD;
    recount(m);
    return true;
}

/* Phase 19A: the operator marks a read message unread again (local state; nothing is sent) */
bool m17l_msgr_mark_unread(m17l_msgr_t *m, uint32_t local)
{
    m17l_msg_t *e = find_in(m->inbox, m->n_inbox, local);
    if (e == NULL)
        return false;
    e->flags |= M17L_MSG_F_UNREAD;
    recount(m);
    return true;
}

static bool delete_from(m17l_msg_t *list, uint8_t *n, uint32_t local)
{
    for (unsigned i = 0; i < *n; i++) {
        if (list[i].local == local) {
            memmove(list + i, list + i + 1, (size_t)(*n - i - 1) * sizeof *list);
            (*n)--;
            return true;
        }
    }
    return false;
}

bool m17l_msgr_delete(m17l_msgr_t *m, uint32_t local)
{
    bool ok = delete_from(m->inbox, &m->n_inbox, local) || delete_from(m->sent, &m->n_sent, local);
    recount(m);
    return ok;
}

const m17l_station_t *m17l_msgr_station_at(const m17l_msgr_t *m, unsigned i)
{
    return i < M17L_MSGR_STATIONS && m->stations[i].addr != 0 ? &m->stations[i] : NULL;
}

/* Slot i: a new text keeps the slot's id, or takes the lowest free one; "" empties the slot (id 0) */
bool m17l_msgr_set_quick(m17l_msgr_t *m, unsigned i, const char *text)
{
    if (i >= M17L_MSGR_QUICK || text == NULL)
        return false;
    if (text[0] == '\0') {
        m->quick[i][0] = '\0';
        m->quick_id[i] = 0;
        m->quick_gen++;
        return true;
    }
    if (!m17l_quick_text_ok(text, strlen(text), M17L_MSGR_QUICK_LEN))
        return false;
    if (m->quick_id[i] == 0) {
        uint8_t id = 1;
        for (unsigned k = 0; k < M17L_MSGR_QUICK; k++)
            if (m->quick_id[k] == id) {
                id++;
                k = (unsigned)-1;       /* rescan: ids are few (32 at most) */
            }
        m->quick_id[i] = id;            /* at most 32 slots, so an id <= 32 is always free */
    }
    strcpy(m->quick[i], text);
    m->quick_gen++;
    return true;
}

/* Move a reply (text and id together) from slot `from` to slot `to`, shifting the ones between; both must hold a
 * reply. Ids stay with their texts, so they stay stable across reordering */
bool m17l_msgr_quick_move(m17l_msgr_t *m, unsigned from, unsigned to)
{
    if (from >= M17L_MSGR_QUICK || to >= M17L_MSGR_QUICK || m->quick[from][0] == '\0' || m->quick[to][0] == '\0')
        return false;
    char t[M17L_MSGR_QUICK_LEN + 1];
    uint8_t id = m->quick_id[from];
    memcpy(t, m->quick[from], sizeof t);
    while (from != to) {
        unsigned nx = to > from ? from + 1u : from - 1u;
        memcpy(m->quick[from], m->quick[nx], sizeof t);
        m->quick_id[from] = m->quick_id[nx];
        from = nx;
    }
    memcpy(m->quick[to], t, sizeof t);
    m->quick_id[to] = id;
    m->quick_gen++;
    return true;
}

/* Delete the reply in slot i: the later ones move up with their ids, the last slot becomes empty (id 0) */
bool m17l_msgr_quick_delete(m17l_msgr_t *m, unsigned i)
{
    if (i >= M17L_MSGR_QUICK || m->quick[i][0] == '\0')
        return false;
    for (; i + 1u < M17L_MSGR_QUICK; i++) {
        memcpy(m->quick[i], m->quick[i + 1u], sizeof m->quick[i]);
        m->quick_id[i] = m->quick_id[i + 1u];
    }
    memset(m->quick[M17L_MSGR_QUICK - 1u], 0, sizeof m->quick[0]);
    m->quick_id[M17L_MSGR_QUICK - 1u] = 0;
    m->quick_gen++;
    return true;
}

uint8_t m17l_msgr_quick_id(const m17l_msgr_t *m, unsigned i)
{
    return i < M17L_MSGR_QUICK ? m->quick_id[i] : 0;
}

/* Text a quick reply may hold: 1..max bytes of strict UTF-8 without control characters (C0, DEL, C1) or bidi
 * formatting marks (ALM, LRM, RLM, LRE..RLO, LRI..PDI). NFC is the desktop's check (it needs Unicode tables) */
bool m17l_quick_text_ok(const char *t, size_t n, size_t max)
{
    const uint8_t *s = (const uint8_t *)t;
    if (n == 0 || n > max || !m17l_utf8_ok(s, n))
        return false;
    for (size_t i = 0; i < n; i++) {
        if (s[i] < 0x20u || s[i] == 0x7Fu)
            return false;
        if (s[i] == 0xC2u && i + 1 < n && s[i + 1] >= 0x80u && s[i + 1] <= 0x9Fu)
            return false;                                       /* U+0080..U+009F */
        if (s[i] == 0xD8u && i + 1 < n && s[i + 1] == 0x9Cu)
            return false;                                       /* U+061C ALM */
        if (s[i] == 0xE2u && i + 2 < n) {
            uint8_t b1 = s[i + 1], b2 = s[i + 2];
            if (b1 == 0x80u && (b2 == 0x8Eu || b2 == 0x8Fu || (b2 >= 0xAAu && b2 <= 0xAEu)))
                return false;                                   /* U+200E/F, U+202A..U+202E */
            if (b1 == 0x81u && b2 >= 0xA6u && b2 <= 0xA9u)
                return false;                                   /* U+2066..U+2069 */
        }
    }
    return true;
}

/* ---- the VD stream queue ----------------------------------------------------------------------------------------- */
static bool vpush(m17l_msgr_t *m, const m17l_vd_msg_t *msg, uint32_t local, uint8_t repeats)
{
    uint8_t enc[M17L_VD_MSG_MAX];
    size_t n = m17l_vd_encode(msg, enc);

    if (m->vtx == NULL || n == 0 || (uint8_t)(m->vq_head - m->vq_tail) >= M17L_VD_TXQ)
        return false;
    if (!m17l_vd_tx_push(m->vtx, enc, n, repeats))
        return false;
    m->vq[m->vq_head % M17L_VD_TXQ] = local;
    m->vq_head++;
    return true;
}

void m17l_msgr_poll(m17l_msgr_t *m)
{
    /* A packet the radio never answered (the radio core ends every request well within this): the outcome is
     * unknown, said as such. A late result for its token is then ignored; nothing is sent again by itself */
    uint32_t t = now(m);
    for (unsigned i = 0; i < m->n_sent; i++) {
        m17l_msg_t *e = &m->sent[i];
        if (e->state == M17L_MSG_SENDING && (uint32_t)(t - e->at_ms) >= M17L_MSGR_RESULT_WAIT_MS) {
            e->state = M17L_MSG_FAILED;
            e->why = M17L_WHY_NO_RESULT;
            e->tok = 0;
            m->c.tx_refused++;
        }
    }
    if (m->vtx == NULL)
        return;
    uint32_t sent = m->vtx->msgs_sent;
    while (m->vtx_sent_seen != sent && m->vq_tail != m->vq_head) {
        uint32_t local = m->vq[m->vq_tail % M17L_VD_TXQ];
        m->vq_tail++;
        m->vtx_sent_seen++;
        m17l_msg_t *e = local != 0 ? find_in(m->sent, m->n_sent, local) : NULL;
        if (e != NULL && e->state == M17L_MSG_QUEUED) {
            e->state = M17L_MSG_SENT;
            m->c.tx_voice_sent++;
        }
    }
    m->vtx_sent_seen = sent;
}

/* ---- sending ----------------------------------------------------------------------------------------------------- */
static void build_vd(const m17l_msgr_t *m, const m17l_msg_t *e, uint64_t dst, m17l_vd_msg_t *msg)
{
    memset(msg, 0, sizeof *msg);
    if (e->flags & M17L_MSG_F_STATUS)
        m17l_vd_set_status(msg, e->code, e->text[0] != '\0' ? e->text : NULL);
    else
        m17l_vd_set_text(msg, e->text);
    msg->id = e->wire_id;
    if (e->flags & M17L_MSG_F_ACKREQ)
        msg->flags |= M17L_VD_F_ACKREQ;
    if (e->via == M17L_VIA_VOICE && dst != BROADCAST) {
        /* in a voice transmission the LSF names whoever the operator talks to: say whom the message is for */
        msg->flags |= M17L_VD_F_DST;
        msg->dst = dst;
    }
    (void)m;
}

static bool transmit(m17l_msgr_t *m, m17l_msg_t *e)
{
    m17l_vd_msg_t msg;
    /* SMS: the text and its NUL. A store limit above the VD one needs the larger buffer (UI task stack) */
    uint8_t buf[(M17L_MSGR_TEXT > M17L_VD_MSG_MAX ? M17L_MSGR_TEXT : M17L_VD_MSG_MAX) + 1];
    size_t n;

    e->at_ms = now(m);
    if (!(e->flags & M17L_MSG_F_SMS) && strlen(e->text) > M17L_VD_TEXT_MAX) {
        e->state = M17L_MSG_FAILED;     /* a VD message (receipt, voice, status) holds 80 bytes: never cut silently */
        e->why = M17L_WHY_TOO_LONG;
        m->c.tx_refused++;
        return false;
    }
    if (own(m) == 0) {
        e->state = M17L_MSG_FAILED;
        e->why = M17L_WHY_IDENTITY;
        m->c.tx_refused++;
        return false;
    }
    if (e->peer == 0) {
        e->state = M17L_MSG_FAILED;
        e->why = M17L_WHY_DESTINATION;
        m->c.tx_refused++;
        return false;
    }
    e->why = M17L_WHY_NONE;
    if (e->via == M17L_VIA_VOICE) {
        build_vd(m, e, e->peer, &msg);
        if (!vpush(m, &msg, e->local, 2)) {
            e->state = M17L_MSG_FAILED;
            e->why = M17L_WHY_QUEUE_FULL;
            m->c.tx_refused++;
            return false;
        }
        e->state = M17L_MSG_QUEUED;
        m->c.tx_voice_queued++;
        return true;
    }
    uint8_t type;
    if (e->flags & M17L_MSG_F_SMS) {
        n = strlen(e->text);
        memcpy(buf, e->text, n + 1);
        n++;
        type = 0x05;
    } else {
        build_vd(m, e, e->peer, &msg);
        n = m17l_vd_encode(&msg, buf);
        type = 0x00;
    }
    e->tok = n != 0 && m->ops.send_packet != NULL ? m->ops.send_packet(m->ops.ctx, e->peer, type, buf, n) : 0;
    if (e->tok == 0) {
        e->state = M17L_MSG_FAILED;
        uint8_t w = m->ops.why != NULL ? m->ops.why(m->ops.ctx) : 0;
        e->why = w != 0 && w < M17L_WHY_COUNT ? w : M17L_WHY_REFUSED;
        m->c.tx_refused++;
        return false;
    }
    e->state = M17L_MSG_SENDING;
    m->c.tx_packets++;
    return true;
}

static uint32_t send_new(m17l_msgr_t *m, uint64_t dst, const char *utf8, bool status, uint8_t code, m17l_via_t via,
                         unsigned opts)
{
    if (dst == 0 || dst > BROADCAST || (via != M17L_VIA_PACKET && via != M17L_VIA_VOICE))
        return 0;
    if (status ? (code == 0 || (utf8 != NULL && utf8[0] != '\0' && !text_fits(utf8, M17L_VD_TEXT_MAX)))
               : !utf8_text_ok(utf8))
        return 0;
    /* longer than a VD message (only with a store limit above 80): standard SMS by packet, never by voice */
    bool long_text = !status && strlen(utf8) > M17L_VD_TEXT_MAX;
    if (long_text && via != M17L_VIA_PACKET)
        return 0;
    /* a receipt was asked for, but the VD message that carries the request holds 80 bytes: never drop it silently.
     * The caller must choose the receipt-less SMS route explicitly (the UI asks the operator first) */
    if (long_text && m->set.ask_receipt && dst != BROADCAST && !(opts & M17L_SEND_NO_RECEIPT_OK))
        return 0;
    m17l_msg_t *e = list_push(m->sent, &m->n_sent, M17L_MSGR_SENT, &m->c.sent_evicted);
    e->local = m->next_local++;
    if (m->next_local == 0)
        m->next_local = 1;
    e->wire_id = m->next_wire++;
    e->peer = dst;
    e->via = (uint8_t)via;
    e->code = code;
    if (status)
        e->flags |= M17L_MSG_F_STATUS;
    if (long_text)
        e->flags |= M17L_MSG_F_SMS | M17L_MSG_F_LONG;  /* no receipt: the VD message that asks for one is 80 bytes */
    else if (m->set.ask_receipt && dst != BROADCAST)
        e->flags |= M17L_MSG_F_ACKREQ;
    else if (!status && via == M17L_VIA_PACKET)
        e->flags |= M17L_MSG_F_SMS;     /* plain text, no receipt: standard M17 SMS, readable by any M17 radio */
    if (utf8 != NULL)
        strncpy(e->text, utf8, M17L_MSGR_TEXT);
    transmit(m, e);
    return e->local;    /* FAILED entries stay, so the operator sees why and can resend */
}

uint32_t m17l_msgr_send_text(m17l_msgr_t *m, uint64_t dst, const char *utf8, m17l_via_t via)
{
    return send_new(m, dst, utf8, false, 0, via, 0);
}

uint32_t m17l_msgr_send_text_opts(m17l_msgr_t *m, uint64_t dst, const char *utf8, m17l_via_t via, unsigned opts)
{
    return send_new(m, dst, utf8, false, 0, via, opts);
}

m17l_route_t m17l_msgr_route(const m17l_msgr_t *m, uint64_t dst, const char *utf8, m17l_via_t via)
{
    size_t n = utf8 != NULL ? strlen(utf8) : 0;
    if (n == 0 || n > M17L_MSGR_TEXT)
        return M17L_ROUTE_TOO_LONG;
    if (n <= M17L_VD_TEXT_MAX)
        return M17L_ROUTE_OK;
    if (via != M17L_VIA_PACKET)
        return M17L_ROUTE_LONG_NO_VOICE;
    return m->set.ask_receipt && dst != BROADCAST ? M17L_ROUTE_LONG_NEEDS_OK : M17L_ROUTE_LONG_SMS;
}

uint32_t m17l_msgr_send_status(m17l_msgr_t *m, uint64_t dst, uint8_t code, const char *utf8, m17l_via_t via)
{
    return send_new(m, dst, utf8, true, code, via, 0);
}

bool m17l_msgr_resend(m17l_msgr_t *m, uint32_t local)
{
    m17l_msg_t *e = find_in(m->sent, m->n_sent, local);
    if (e == NULL || e->state == M17L_MSG_SENDING || e->state == M17L_MSG_QUEUED || e->state == M17L_MSG_DELIVERED)
        return false;
    return transmit(m, e);   /* the same wire id: the peer's duplicate filter keeps one copy */
}

void m17l_msgr_tx_result_why(m17l_msgr_t *m, uint32_t token, bool sent, uint8_t why)
{
    for (unsigned i = 0; i < m->n_sent; i++) {
        m17l_msg_t *e = &m->sent[i];
        if (e->tok == token && token != 0 && e->state == M17L_MSG_SENDING) {
            e->state = sent ? M17L_MSG_SENT : M17L_MSG_FAILED;
            e->why = sent ? M17L_WHY_NONE : (why != 0 && why < M17L_WHY_COUNT ? why : M17L_WHY_REFUSED);
            e->tok = 0;
            if (!sent)
                m->c.tx_refused++;
            return;
        }
    }
}

void m17l_msgr_tx_result(m17l_msgr_t *m, uint32_t token, bool sent)
{
    /* a failure's reason from the binding (ops.why) when it has one, else the plain "refused" */
    uint8_t why = M17L_WHY_REFUSED;
    if (!sent && m->ops.why != NULL) {
        uint8_t w = m->ops.why(m->ops.ctx);
        if (w != M17L_WHY_NONE)
            why = w;
    }
    m17l_msgr_tx_result_why(m, token, sent, why);
}

const char *m17l_why_name(uint8_t why)
{
    static const char *const n[M17L_WHY_COUNT] = {
        "none", "busy", "identity", "destination", "config", "inhibit", "not_now", "mode", "prepare", "tx_failed",
        "timeout", "slot_busy", "too_long", "queue_full", "no_result", "refused",
    };
    return why < M17L_WHY_COUNT ? n[why] : "refused";
}

void m17l_msgr_voice_tx_start(m17l_msgr_t *m)
{
    m17l_vd_msg_t msg;

    if (m->vtx == NULL || own(m) == 0)
        return;
    if (m->set.share_location && m->ops.location != NULL) {
        m17l_vd_location_t l;
        memset(&msg, 0, sizeof msg);
        if (m->ops.location(m->ops.ctx, &l) && m17l_vd_set_location(&msg, &l)) {
            msg.id = m->next_wire++;
            if (vpush(m, &msg, 0, 1))
                m->c.reports_queued++;
        }
    }
    if (m->set.share_battery && m->ops.battery != NULL) {
        m17l_vd_battery_t b;
        memset(&msg, 0, sizeof msg);
        if (m->ops.battery(m->ops.ctx, &b) && m17l_vd_set_battery(&msg, &b)) {
            msg.id = m->next_wire++;
            if (vpush(m, &msg, 0, 1))
                m->c.reports_queued++;
        }
    }
}

#if defined(M17L_APPS_POSREP) && M17L_APPS_POSREP
uint32_t m17l_msgr_send_location(m17l_msgr_t *m, const m17l_vd_location_t *l)
{
    m17l_vd_msg_t msg;
    uint8_t buf[M17L_VD_MSG_MAX];
    size_t n;

    if (own(m) == 0 || m->ops.send_packet == NULL)
        return 0;
    memset(&msg, 0, sizeof msg);
    if (!m17l_vd_set_location(&msg, l))
        return 0;
    msg.id = m->next_wire;
    n = m17l_vd_encode(&msg, buf);
    if (n == 0)
        return 0;
    uint32_t tok = m->ops.send_packet(m->ops.ctx, BROADCAST, 0x00, buf, n);
    if (tok != 0) {
        m->next_wire++;     /* a refused report does not use an id up */
        m->c.tx_packets++;
    }
    return tok;
}
#endif

/* ---- receiving --------------------------------------------------------------------------------------------------- */
static bool for_us(const m17l_msgr_t *m, uint64_t target)
{
    uint64_t me = own(m);
    return me == 0 || target == me || target == BROADCAST;
}

/* Phase 19B: the class of a received message's destination, from the address the radio decoded */
static uint8_t dst_class(const m17l_msgr_t *m, uint64_t target)
{
    uint64_t me = own(m);
    if (target == BROADCAST)
        return M17L_DST_BCAST;
    return me != 0 && target == me ? (uint8_t)M17L_DST_ME : (uint8_t)M17L_DST_OTHER;
}

static m17l_msg_t *inbox_add(m17l_msgr_t *m, uint64_t src, uint64_t target, const char *text, uint8_t flags,
                             uint16_t wire)
{
    m17l_msg_t *e = list_push(m->inbox, &m->n_inbox, M17L_MSGR_INBOX, &m->c.inbox_evicted);
    e->local = m->next_local++;
    if (m->next_local == 0)
        m->next_local = 1;
    e->wire_id = wire;
    e->peer = src;
    e->at_ms = now(m);
    e->state = M17L_MSG_DELIVERED;
    e->dst = dst_class(m, target);
    e->flags = (uint8_t)(flags | M17L_MSG_F_UNREAD | (e->dst == M17L_DST_BCAST ? M17L_MSG_F_BCAST : 0u));
    strncpy(e->text, text, M17L_MSGR_TEXT);
    recount(m);
    if (m->ops.notify != NULL)
        m->ops.notify(m->ops.ctx, e);
    return e;
}

static m17l_station_t *station(m17l_msgr_t *m, uint64_t addr)
{
    m17l_station_t *oldest = &m->stations[0];
    for (unsigned i = 0; i < M17L_MSGR_STATIONS; i++) {
        m17l_station_t *s = &m->stations[i];
        if (s->addr == addr)
            return s;
        if (s->addr == 0 || (oldest->addr != 0 && (int32_t)(s->at_ms - oldest->at_ms) < 0))
            oldest = s;
    }
    memset(oldest, 0, sizeof *oldest);
    oldest->addr = addr;
    return oldest;
}

static void handle(m17l_msgr_t *m, uint64_t src, uint64_t lsf_dst, const m17l_vd_msg_t *msg, bool dup, bool voice)
{
    uint64_t target = (msg->flags & M17L_VD_F_DST) ? msg->dst : lsf_dst;

    if (msg->type == M17L_VD_ACK) {
        uint16_t acked;
        uint8_t result;
        if (dup || !for_us(m, target) || !m17l_vd_get_ack(msg, &acked, &result))
            return;
        for (unsigned i = 0; i < m->n_sent; i++) {
            m17l_msg_t *e = &m->sent[i];
            if (e->wire_id == acked && (e->peer == src || e->peer == BROADCAST) && result != M17L_VD_ACK_REJECT &&
                e->state != M17L_MSG_FAILED) {
                e->state = M17L_MSG_DELIVERED;
                m->c.rx_acks++;
                return;
            }
        }
        return;
    }
    if (msg->type == M17L_VD_LINKTEST || msg->type == M17L_VD_ECHO)
        return;                         /* the link tester's (m17l_lt.h) */
    if (!for_us(m, target)) {
        m->c.rx_not_for_us++;
        return;
    }
    if ((msg->flags & M17L_VD_F_ACKREQ) && m->set.receipts && src != 0 && own(m) != 0) {
        /* the receipt rides on our next own voice+data transmission: the messenger never keys by itself */
        m17l_vd_msg_t ack;
        memset(&ack, 0, sizeof ack);
        m17l_vd_set_ack(&ack, msg->id, dup ? M17L_VD_ACK_DUP : M17L_VD_ACK_OK);
        ack.id = m->next_wire++;
        ack.flags = M17L_VD_F_DST;
        ack.dst = src;
        if (vpush(m, &ack, 0, 2))
            m->c.tx_acks_queued++;
    }
    if (dup) {
        m->c.rx_dup++;
        return;
    }
    m->c.rx_vd++;
    char text[M17L_MSGR_TEXT + 1];
    m17l_station_t *s;
    switch (msg->type) {
    case M17L_VD_TEXT:
        if (m17l_vd_get_text(msg, text, sizeof text))
            inbox_add(m, src, target, text, voice ? M17L_MSG_F_VOICE : 0, msg->id);
        break;
    case M17L_VD_STATUS: {
        s = station(m, src);
        s->has_status = true;
        s->status = msg->body[0];
        s->at_ms = now(m);
        if (!m17l_vd_get_text(msg, text, sizeof text))
            text[0] = '\0';
        m17l_msg_t *e = inbox_add(m, src, target, text, (uint8_t)(M17L_MSG_F_STATUS | (voice ? M17L_MSG_F_VOICE : 0)), msg->id);
        e->code = msg->body[0];
        break;
    }
    case M17L_VD_LOCATION:
        s = station(m, src);
        s->has_loc = m17l_vd_get_location(msg, &s->loc);
        s->at_ms = now(m);
        m->c.rx_reports++;
        break;
    case M17L_VD_BATTERY:
        s = station(m, src);
        s->has_bat = m17l_vd_get_battery(msg, &s->bat);
        s->at_ms = now(m);
        m->c.rx_reports++;
        break;
    case M17L_VD_TELEMETRY:
        s = station(m, src);
        s->tele_n = (uint8_t)(msg->len / 5u > 4u ? 4u : msg->len / 5u);
        for (unsigned i = 0; i < s->tele_n; i++) {
            const uint8_t *p = msg->body + 5 * i;
            s->tele_ch[i] = p[0];
            s->tele_val[i] = (int32_t)(((uint32_t)p[1] << 24) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 8) | p[4]);
        }
        s->at_ms = now(m);
        m->c.rx_reports++;
        break;
    default:
        break;
    }
}

void m17l_msgr_rx_sms(m17l_msgr_t *m, uint64_t src, uint64_t dst, const char *utf8)
{
    if (!for_us(m, dst)) {
        m->c.rx_not_for_us++;
        return;
    }
    if (utf8 == NULL || !utf8_text_ok(utf8)) {
        char cut[M17L_MSGR_TEXT + 1];
        if (utf8 == NULL || utf8[0] == '\0')
            return;
        /* longer than our store (or invalid past some point): keep what fits, on a character boundary, and say so */
        size_t n = utf8_prefix(utf8, strlen(utf8), M17L_MSGR_TEXT);
        if (n == 0)
            return;
        memcpy(cut, utf8, n);
        cut[n] = '\0';
        m->c.rx_sms++;
        m->c.rx_cut++;
        inbox_add(m, src, dst, cut, M17L_MSG_F_SMS | M17L_MSG_F_CUT, 0);
        return;
    }
    m->c.rx_sms++;
    inbox_add(m, src, dst, utf8, M17L_MSG_F_SMS, 0);
}

bool m17l_msgr_rx_packet(m17l_msgr_t *m, uint64_t src, uint64_t dst, const uint8_t *data, size_t len)
{
    m17l_vd_msg_t msg;

    if (data == NULL || len < M17L_VD_HDR_MIN || data[0] != M17L_VD_MAGIC)
        return false;
    m17l_vd_rx_result_t r = m17l_vd_rx_message(&m->rx, src, data, len, now(m), &msg);
    if (r == M17L_VD_RX_NONE)
        return true;
    handle(m, src, dst, &msg, r == M17L_VD_RX_DUP, false);
    return true;
}

void m17l_msgr_rx_slot(m17l_msgr_t *m, uint64_t src, uint64_t dst, const uint8_t slot[8], bool lost)
{
    m17l_vd_msg_t msg;
    m17l_vd_rx_result_t r = m17l_vd_rx_slot(&m->rx, src, slot, lost, now(m), &msg);
    if (r != M17L_VD_RX_NONE)
        handle(m, src, dst, &msg, r == M17L_VD_RX_DUP, true);
}

void m17l_msgr_rx_end(m17l_msgr_t *m)
{
    m17l_vd_rx_end(&m->rx);
}

/* ---- persistence ------------------------------------------------------------------------------------------------- */
uint32_t m17l_crc32(const uint8_t *data, size_t len)
{
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < len; i++) {
        crc ^= data[i];
        for (unsigned b = 0; b < 8; b++)
            crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
    }
    return ~crc;
}

#define IMG_MAGIC 0x4D31374Du   /* "M17M" */
#define IMG_VERSION 1u         /* the default sizes (80 / 8 x 24) and quick ids 1..8 in slot order */
#define IMG_VERSION_SIZES 2u   /* + text limit, quick count, quick length and one id per quick reply */
#define V1_TEXT 80u
#define V1_QUICK 8u
#define V1_QUICK_LEN 24u

typedef struct {
    uint8_t *p;
    size_t at, cap;
    bool ok;
} wr_t;

static void w8(wr_t *w, uint8_t v) { if (w->at < w->cap) w->p[w->at++] = v; else w->ok = false; }
static void w16(wr_t *w, uint16_t v) { w8(w, (uint8_t)(v >> 8)); w8(w, (uint8_t)v); }
static void w32(wr_t *w, uint32_t v) { w16(w, (uint16_t)(v >> 16)); w16(w, (uint16_t)v); }
static void w48(wr_t *w, uint64_t v) { w16(w, (uint16_t)(v >> 32)); w32(w, (uint32_t)v); }
static void wstr(wr_t *w, const char *s, size_t max)
{
    size_t n = strlen(s);
    if (n > max) n = max;
    w8(w, (uint8_t)n);
    for (size_t i = 0; i < n; i++) w8(w, (uint8_t)s[i]);
}

typedef struct {
    const uint8_t *p;
    size_t at, len;
    bool ok;
} rd_t;

static uint8_t r8(rd_t *r) { if (r->at < r->len) return r->p[r->at++]; r->ok = false; return 0; }
static uint16_t r16(rd_t *r) { uint16_t h = r8(r); return (uint16_t)((h << 8) | r8(r)); }
static uint32_t r32(rd_t *r) { uint32_t h = r16(r); return (h << 16) | r16(r); }
static uint64_t r48(rd_t *r) { uint64_t h = r16(r); return (h << 32) | r32(r); }
/* A string of at most `limit` bytes (the image's own limit) kept in out (max + 1 bytes, this build's limit). A longer
 * one keeps its longest valid prefix of at most max bytes and sets *cut; invalid UTF-8 within max fails the image */
static bool rstr(rd_t *r, char *out, size_t max, size_t limit, bool *cut)
{
    size_t n = r8(r), k = n > max ? max : n;
    if (n > limit) { r->ok = false; return false; }
    for (size_t i = 0; i < n; i++) {
        uint8_t c = r8(r);
        if (i < k) out[i] = (char)c;
    }
    if (n > k) {
        k = utf8_prefix(out, k, max);
        *cut = true;
    }
    out[k] = '\0';
    return r->ok && m17l_utf8_ok((const uint8_t *)out, k) && (n == 0 || k > 0);
}

static void wmsg(wr_t *w, const m17l_msg_t *e)
{
    w32(w, e->local);
    w16(w, e->wire_id);
    w48(w, e->peer);
    /* SENDING and QUEUED do not survive a restart: the radio forgot them, so they load as FAILED (resend by hand) */
    w8(w, e->state == M17L_MSG_SENDING || e->state == M17L_MSG_QUEUED ? (uint8_t)M17L_MSG_FAILED : e->state);
    w8(w, e->via);
    w8(w, e->flags);
    w8(w, e->code);
    wstr(w, e->text, M17L_MSGR_TEXT);
}

static bool rmsg(rd_t *r, m17l_msg_t *e, size_t text_limit)
{
    bool cut = false;
    memset(e, 0, sizeof *e);
    e->local = r32(r);
    e->wire_id = r16(r);
    e->peer = r48(r);
    e->state = r8(r);
    e->via = r8(r);
    e->flags = r8(r);
    e->code = r8(r);
    if (!rstr(r, e->text, M17L_MSGR_TEXT, text_limit, &cut))
        return false;
    if (cut)
        e->flags |= M17L_MSG_F_CUT;
    return e->local != 0 && e->state <= M17L_MSG_FAILED && e->via <= 1;
}

/* Version 1 holds the default sizes with ids 1..n in slot order (an empty slot has id 0); anything else needs 2 */
static bool v1_enough(const m17l_msgr_t *m)
{
    if (!M17L_MSGR_SIZES_DEFAULT)
        return false;
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
        if (m->quick_id[i] != (m->quick[i][0] != '\0' ? i + 1u : 0u))
            return false;
    return true;
}

/* Phase 19B: the image records destinations (each received message's M17L_MSG_F_BCAST is then meaningful) only when
 * every received message had one: a message loaded from an older image must not come back as "to one station" */
static bool dst_all_known(const m17l_msgr_t *m)
{
    for (unsigned i = 0; i < m->n_inbox; i++)
        if (m->inbox[i].dst == M17L_DST_UNKNOWN)
            return false;
    return true;
}

size_t m17l_msgr_save(const m17l_msgr_t *m, uint8_t *out, size_t cap)
{
    wr_t w = { out, 0, cap, true };
    bool v1 = v1_enough(m);

    w32(&w, IMG_MAGIC);
    w8(&w, v1 ? IMG_VERSION : IMG_VERSION_SIZES);
    w16(&w, 0);                         /* length, patched below */
    w8(&w, (uint8_t)(0 /* bit 0 share_location: never stored (Phase 16) */ | (m->set.share_battery ? 2 : 0) | (m->set.receipts ? 4 : 0) |
                     (m->set.ask_receipt ? 8 : 0) | (m->set.via ? 16 : 0) | (dst_all_known(m) ? M17L_MSGR_IMG_DST : 0)));
    w32(&w, m->next_local);
    w16(&w, m->next_wire);
    if (!v1) {
        w8(&w, (uint8_t)M17L_MSGR_TEXT);
        w8(&w, (uint8_t)M17L_MSGR_QUICK);
        w8(&w, (uint8_t)M17L_MSGR_QUICK_LEN);
    }
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++) {
        if (!v1)
            w8(&w, m->quick_id[i]);
        wstr(&w, m->quick[i], M17L_MSGR_QUICK_LEN);
    }
    w8(&w, m->n_inbox);
    for (unsigned i = 0; i < m->n_inbox; i++)
        wmsg(&w, &m->inbox[i]);
    w8(&w, m->n_sent);
    for (unsigned i = 0; i < m->n_sent; i++)
        wmsg(&w, &m->sent[i]);
    if (!w.ok || w.at + 4 > cap)
        return 0;
    out[5] = (uint8_t)((w.at + 4) >> 8);
    out[6] = (uint8_t)(w.at + 4);
    uint32_t crc = m17l_crc32(out, w.at);
    w32(&w, crc);
    return w.ok ? w.at : 0;
}

/* One pass over an image: into m when m is not NULL (only after a pass with NULL accepted the whole image, so a bad
 * image changes nothing). Keeps the stack small: the radio's UI task has about 2 KB */
static bool parse(m17l_msgr_t *m, const uint8_t *in, size_t len)
{
    rd_t r = { in, 0, len, true };
    m17l_msg_t scratch;
    char qbuf[M17L_MSGR_QUICK_LEN + 1];
    uint8_t ids[M17L_MSGR_QUICK];

    if (in == NULL || len < 11 || r32(&r) != IMG_MAGIC)
        return false;
    uint8_t ver = r8(&r);
    if (ver != IMG_VERSION && ver != IMG_VERSION_SIZES)
        return false;
    size_t total = r16(&r);
    if (total != len || m17l_crc32(in, len - 4) !=
        (((uint32_t)in[len - 4] << 24) | ((uint32_t)in[len - 3] << 16) | ((uint32_t)in[len - 2] << 8) | in[len - 1]))
        return false;
    r.len = len - 4;
    uint8_t f = r8(&r);
    uint32_t next_local = r32(&r);
    uint16_t next_wire = r16(&r);
    if (m != NULL) {
        /* Phase 16: position sharing is off after every start, also when a stored image (or one written by an older
         * version with bit 0 set) is restored: bit 0 is ignored and the setting is never stored */
        m->set.share_location = false;
        m->set.share_battery = (f & 2) != 0;
        m->set.receipts = (f & 4) != 0;
        m->set.ask_receipt = (f & 8) != 0;
        m->set.via = (f & 16) ? M17L_VIA_VOICE : M17L_VIA_PACKET;
        m->next_wire = next_wire;
    }
    unsigned text_limit = V1_TEXT, qn = V1_QUICK, qlen = V1_QUICK_LEN;
    if (ver == IMG_VERSION_SIZES) {
        text_limit = r8(&r);
        qn = r8(&r);
        qlen = r8(&r);
        if (text_limit < V1_TEXT || qn == 0 || qn > 32u || qlen == 0 || qlen > text_limit)
            return false;
    }
    /* quick replies: those past this build's count are dropped, missing ones stay empty; a cut one keeps its id */
    memset(ids, 0, sizeof ids);
    if (m != NULL) {
        memset(m->quick, 0, sizeof m->quick);
        memset(m->quick_id, 0, sizeof m->quick_id);
        m->quick_gen++;
    }
    for (unsigned i = 0; i < qn; i++) {
        bool cut = false, keep = i < M17L_MSGR_QUICK;
        uint8_t id = ver == IMG_VERSION_SIZES ? r8(&r) : (uint8_t)(i + 1u);
        char *dst = keep && m != NULL ? m->quick[i] : qbuf;
        if (!rstr(&r, dst, M17L_MSGR_QUICK_LEN, qlen, &cut))
            return false;
        if (ver != IMG_VERSION_SIZES && dst[0] == '\0')
            id = 0;
        if (id > 99u || (id == 0) != (dst[0] == '\0'))
            return false;               /* an id for each text, 1..99 */
        if (!keep || id == 0)
            continue;
        for (unsigned k = 0; k < i; k++)
            if (ids[k] == id)
                return false;           /* ids are unique */
        ids[i] = id;
        if (m != NULL)
            m->quick_id[i] = id;
    }
    for (unsigned list = 0; list < 2; list++) {
        uint8_t n = r8(&r), cap = list == 0 ? M17L_MSGR_INBOX : M17L_MSGR_SENT;
        if (n > cap)
            return false;
        for (unsigned i = 0; i < n; i++) {
            m17l_msg_t *e = m == NULL ? &scratch : list == 0 ? &m->inbox[i] : &m->sent[i];
            if (!rmsg(&r, e, text_limit))
                return false;
            if (e->local >= next_local)
                next_local = e->local + 1;   /* ids stay unique */
        }
        if (m != NULL) {
            if (list == 0) {
                m->n_inbox = n;
                /* Phase 19B: destinations only when the writer recorded them; older images: not recorded */
                for (unsigned i = 0; i < n; i++) {
                    if (!(f & M17L_MSGR_IMG_DST))
                        m->inbox[i].flags &= (uint8_t)~M17L_MSG_F_BCAST;
                    m->inbox[i].dst = !(f & M17L_MSGR_IMG_DST) ? (uint8_t)M17L_DST_UNKNOWN :
                                      (m->inbox[i].flags & M17L_MSG_F_BCAST) ? (uint8_t)M17L_DST_BCAST :
                                      (uint8_t)M17L_DST_STATION;
                }
            }
            else
                m->n_sent = n;
        }
    }
    if (!r.ok || r.at != r.len || next_local == 0)
        return false;
    if (m != NULL) {
        m->next_local = next_local;
        recount(m);
    }
    return true;
}

bool m17l_msgr_load(m17l_msgr_t *m, const uint8_t *in, size_t len)
{
    return parse(NULL, in, len) && parse(m, in, len);
}
