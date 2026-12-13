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

void m17l_msgr_quick_defaults(m17l_msgr_t *m)
{
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
        m17l_msgr_set_quick(m, i, default_quick[i]);
}

const char *m17l_state_name(uint8_t state)
{
    static const char *const names[] = { "queued", "sending", "sent", "delivered", "failed" };
    return state <= M17L_MSG_FAILED ? names[state] : "?";
}

static bool utf8_text_ok(const char *t)
{
    m17l_vd_msg_t probe;
    memset(&probe, 0, sizeof probe);
    return m17l_vd_set_text(&probe, t);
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

bool m17l_msgr_set_quick(m17l_msgr_t *m, unsigned i, const char *text)
{
    if (i >= M17L_MSGR_QUICK || text == NULL || strlen(text) > M17L_MSGR_QUICK_LEN || !utf8_text_ok(text))
        return false;
    strcpy(m->quick[i], text);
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
    uint8_t buf[M17L_VD_MSG_MAX + 1];
    size_t n;

    e->at_ms = now(m);
    if (own(m) == 0) {
        e->state = M17L_MSG_FAILED;
        m->c.tx_refused++;
        return false;
    }
    if (e->via == M17L_VIA_VOICE) {
        build_vd(m, e, e->peer, &msg);
        if (!vpush(m, &msg, e->local, 2)) {
            e->state = M17L_MSG_FAILED;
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
        m->c.tx_refused++;
        return false;
    }
    e->state = M17L_MSG_SENDING;
    m->c.tx_packets++;
    return true;
}

static uint32_t send_new(m17l_msgr_t *m, uint64_t dst, const char *utf8, bool status, uint8_t code, m17l_via_t via)
{
    if (dst == 0 || dst > BROADCAST || (via != M17L_VIA_PACKET && via != M17L_VIA_VOICE))
        return 0;
    if (status ? (code == 0 || (utf8 != NULL && utf8[0] != '\0' && !utf8_text_ok(utf8))) : !utf8_text_ok(utf8))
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
    if (m->set.ask_receipt && dst != BROADCAST)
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
    return send_new(m, dst, utf8, false, 0, via);
}

uint32_t m17l_msgr_send_status(m17l_msgr_t *m, uint64_t dst, uint8_t code, const char *utf8, m17l_via_t via)
{
    return send_new(m, dst, utf8, true, code, via);
}

bool m17l_msgr_resend(m17l_msgr_t *m, uint32_t local)
{
    m17l_msg_t *e = find_in(m->sent, m->n_sent, local);
    if (e == NULL || e->state == M17L_MSG_SENDING || e->state == M17L_MSG_QUEUED || e->state == M17L_MSG_DELIVERED)
        return false;
    return transmit(m, e);   /* the same wire id: the peer's duplicate filter keeps one copy */
}

void m17l_msgr_tx_result(m17l_msgr_t *m, uint32_t token, bool sent)
{
    for (unsigned i = 0; i < m->n_sent; i++) {
        m17l_msg_t *e = &m->sent[i];
        if (e->tok == token && token != 0 && e->state == M17L_MSG_SENDING) {
            e->state = sent ? M17L_MSG_SENT : M17L_MSG_FAILED;
            e->tok = 0;
            if (!sent)
                m->c.tx_refused++;
            return;
        }
    }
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

/* ---- receiving --------------------------------------------------------------------------------------------------- */
static bool for_us(const m17l_msgr_t *m, uint64_t target)
{
    uint64_t me = own(m);
    return me == 0 || target == me || target == BROADCAST;
}

static m17l_msg_t *inbox_add(m17l_msgr_t *m, uint64_t src, const char *text, uint8_t flags, uint16_t wire)
{
    m17l_msg_t *e = list_push(m->inbox, &m->n_inbox, M17L_MSGR_INBOX, &m->c.inbox_evicted);
    e->local = m->next_local++;
    if (m->next_local == 0)
        m->next_local = 1;
    e->wire_id = wire;
    e->peer = src;
    e->at_ms = now(m);
    e->state = M17L_MSG_DELIVERED;
    e->flags = (uint8_t)(flags | M17L_MSG_F_UNREAD);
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
            inbox_add(m, src, text, voice ? M17L_MSG_F_VOICE : 0, msg->id);
        break;
    case M17L_VD_STATUS: {
        s = station(m, src);
        s->has_status = true;
        s->status = msg->body[0];
        s->at_ms = now(m);
        if (!m17l_vd_get_text(msg, text, sizeof text))
            text[0] = '\0';
        m17l_msg_t *e = inbox_add(m, src, text, (uint8_t)(M17L_MSG_F_STATUS | (voice ? M17L_MSG_F_VOICE : 0)), msg->id);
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
        /* longer than our store: keep what fits, on a character boundary */
        size_t n = strlen(utf8) > M17L_MSGR_TEXT ? M17L_MSGR_TEXT : strlen(utf8);
        memcpy(cut, utf8, n);
        cut[n] = '\0';
        while (n > 0 && !utf8_text_ok(cut))
            cut[--n] = '\0';
        if (n == 0)
            return;
        m->c.rx_sms++;
        inbox_add(m, src, cut, M17L_MSG_F_SMS, 0);
        return;
    }
    m->c.rx_sms++;
    inbox_add(m, src, utf8, M17L_MSG_F_SMS, 0);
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
#define IMG_VERSION 1u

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
static bool rstr(rd_t *r, char *out, size_t max)
{
    size_t n = r8(r);
    if (n > max) { r->ok = false; return false; }
    for (size_t i = 0; i < n; i++) out[i] = (char)r8(r);
    out[n] = '\0';
    return r->ok && (n == 0 || utf8_text_ok(out));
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

static bool rmsg(rd_t *r, m17l_msg_t *e)
{
    memset(e, 0, sizeof *e);
    e->local = r32(r);
    e->wire_id = r16(r);
    e->peer = r48(r);
    e->state = r8(r);
    e->via = r8(r);
    e->flags = r8(r);
    e->code = r8(r);
    return rstr(r, e->text, M17L_MSGR_TEXT) && e->local != 0 && e->state <= M17L_MSG_FAILED && e->via <= 1;
}

size_t m17l_msgr_save(const m17l_msgr_t *m, uint8_t *out, size_t cap)
{
    wr_t w = { out, 0, cap, true };

    w32(&w, IMG_MAGIC);
    w8(&w, IMG_VERSION);
    w16(&w, 0);                         /* length, patched below */
    w8(&w, (uint8_t)((m->set.share_location ? 1 : 0) | (m->set.share_battery ? 2 : 0) | (m->set.receipts ? 4 : 0) |
                     (m->set.ask_receipt ? 8 : 0) | (m->set.via ? 16 : 0)));
    w32(&w, m->next_local);
    w16(&w, m->next_wire);
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
        wstr(&w, m->quick[i], M17L_MSGR_QUICK_LEN);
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

    if (in == NULL || len < 11 || r32(&r) != IMG_MAGIC || r8(&r) != IMG_VERSION)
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
        m->set.share_location = (f & 1) != 0;
        m->set.share_battery = (f & 2) != 0;
        m->set.receipts = (f & 4) != 0;
        m->set.ask_receipt = (f & 8) != 0;
        m->set.via = (f & 16) ? M17L_VIA_VOICE : M17L_VIA_PACKET;
        m->next_wire = next_wire;
    }
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
        if (!rstr(&r, m != NULL ? m->quick[i] : qbuf, M17L_MSGR_QUICK_LEN))
            return false;
    for (unsigned list = 0; list < 2; list++) {
        uint8_t n = r8(&r), cap = list == 0 ? M17L_MSGR_INBOX : M17L_MSGR_SENT;
        if (n > cap)
            return false;
        for (unsigned i = 0; i < n; i++) {
            m17l_msg_t *e = m == NULL ? &scratch : list == 0 ? &m->inbox[i] : &m->sent[i];
            if (!rmsg(&r, e))
                return false;
            if (e->local >= next_local)
                next_local = e->local + 1;   /* ids stay unique */
        }
        if (m != NULL) {
            if (list == 0)
                m->n_inbox = n;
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
