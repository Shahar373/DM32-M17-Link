/* SPDX-License-Identifier: MIT */
/* M17Link applications service (m17l_apps.h) */
#include "m17l_apps.h"

#include <stdio.h>
#include <string.h>

#if defined(__GNUC__)
#define BARRIER() __asm__ __volatile__("" ::: "memory")
#else
#define BARRIER() do { } while (0)
#endif

#define BROADCAST 0xFFFFFFFFFFFFull
#define SAVE_DELAY_MS 5000u
#ifndef M17L_APPS_NO_PERSIST
#define M17L_APPS_NO_PERSIST 0
#endif
/* the save image's buffer: 4096 bytes, or what a larger messenger (CONFIG_M17LINK_MSG_LONG) can write */
#define IMG_MAX (M17L_MSGR_IMG_MAX > 4096u ? M17L_MSGR_IMG_MAX : 4096u)

/* ---- ops trampolines ---- */
static uint32_t a_send(void *c, uint64_t dst, uint8_t t, const uint8_t *d, size_t n)
{
    m17l_apps_t *a = c;
    return a->ops.send_packet != NULL ? a->ops.send_packet(a->ops.ctx, dst, t, d, n) : 0;
}
static uint64_t a_own(void *c) { m17l_apps_t *a = c; return a->ops.own != NULL ? a->ops.own(a->ops.ctx) : 0; }
static uint32_t a_now(void *c) { m17l_apps_t *a = c; return a->ops.now_ms != NULL ? a->ops.now_ms(a->ops.ctx) : 0; }
static void a_notify(void *c, const m17l_msg_t *m)
{
    m17l_apps_t *a = c;
    a->dirty = true;
    if (a->ops.notify != NULL)
        a->ops.notify(a->ops.ctx, m);
}
static uint8_t a_why(void *c) { m17l_apps_t *a = c; return a->ops.packet_why != NULL ? a->ops.packet_why(a->ops.ctx) : 0; }
static bool a_loc(void *c, m17l_vd_location_t *o) { m17l_apps_t *a = c; return a->ops.location != NULL && a->ops.location(a->ops.ctx, o); }
static bool a_bat(void *c, m17l_vd_battery_t *o) { m17l_apps_t *a = c; return a->ops.battery != NULL && a->ops.battery(a->ops.ctx, o); }

void m17l_apps_init(m17l_apps_t *a, const m17l_apps_ops_t *ops)
{
    memset(a, 0, sizeof *a);
    if (ops != NULL)
        a->ops = *ops;
    m17l_vd_tx_init(&a->vtx);
    m17l_msgr_ops_t mo = {a_send, a_own, a_now, a_notify, a_loc, a_bat, a, a_why};
    m17l_msgr_init(&a->msgr, &mo, &a->vtx);
    m17l_lt_ops_t lo = {a_send, a_own, a};
    m17l_lt_init(&a->lt, &lo);
#if M17L_APPS_SCOPE
    m17l_scope_init(&a->scope, &a->ops.scope);
#endif
#if !M17L_APPS_NO_PERSIST
    if (a->ops.load != NULL) {
        static uint8_t img[IMG_MAX];
        size_t n = 0;
        if (a->ops.load(a->ops.ctx, img, sizeof img, &n) && n > 0 && m17l_msgr_load(&a->msgr, img, n))
            a->c.loads++;
    }
#endif
}

/* ---- real-time producers (M17 receiver task) ---- */
void m17l_apps_rx_slot(m17l_apps_t *a, uint64_t src, uint64_t dst, const uint8_t *data8)
{
    uint8_t h = a->slot_head;
    if ((uint8_t)(h - a->slot_tail) >= M17L_APPS_SLOT_RING) {
        a->c.slots_dropped++;
        return;
    }
    m17l_apps_slot_t *s = &a->slot_ring[h % M17L_APPS_SLOT_RING];
    s->src = src;
    s->dst = dst;
    s->lost = data8 == NULL;
    if (data8 != NULL)
        memcpy(s->data, data8, 8);
    BARRIER();
    a->slot_head = (uint8_t)(h + 1);
    a->c.slots_in++;
    uint8_t depth = (uint8_t)(h + 1 - a->slot_tail);
    if (depth > a->c.slot_hwm)
        a->c.slot_hwm = depth;
}

void m17l_apps_rx_packet(m17l_apps_t *a, uint64_t src, uint64_t dst, uint8_t type, const uint8_t *data, size_t len)
{
    if (len > M17L_APPS_PKT_MAX) {
        a->c.pkts_too_long++;
        if (type != 0x05)
            return;
        /* an SMS longer than this radio stores (another radio may send up to 821 bytes): keep its start. The
         * messenger cuts it on a character boundary and marks it M17L_MSG_F_CUT, so the UI can say so */
        len = M17L_APPS_PKT_MAX;
    }
    if (type != 0x05 && !(type == 0x00 && len >= M17L_VD_HDR_MIN && data[0] == M17L_VD_MAGIC))
        return;                         /* only SMS and VD messages are ours: everything else costs nothing */
    uint8_t h = a->pkt_head;
    if ((uint8_t)(h - a->pkt_tail) >= M17L_APPS_PKT_RING) {
        a->c.pkts_dropped++;
        return;
    }
    m17l_apps_pkt_t *p = &a->pkt_ring[h % M17L_APPS_PKT_RING];
    p->src = src;
    p->dst = dst;
    p->type = type;
    p->len = (uint8_t)len;
    memcpy(p->data, data, len);
    BARRIER();
    a->pkt_head = (uint8_t)(h + 1);
    a->c.pkts_in++;
    uint8_t depth = (uint8_t)(h + 1 - a->pkt_tail);
    if (depth > a->c.pkt_hwm)
        a->c.pkt_hwm = depth;
}

/* ---- audio callback ---- */
bool m17l_apps_tx_data(m17l_apps_t *a, uint8_t out[8], uint32_t now_ms)
{
    a->c.tx_data_calls++;
    /* a gap means a new transmission: a message cut by the last one's end starts over (its receiver lost it) */
    if ((uint32_t)(now_ms - a->tx_last_ms) > 200u && a->vtx.off != 0) {
        m17l_vd_tx_restart(&a->vtx);
        a->c.tx_restarts++;
    }
    a->tx_last_ms = now_ms;
    bool filled = m17l_vd_tx_slot(&a->vtx, out);
    if (filled)
        a->c.tx_data_filled++;
    return filled;
}

/* ---- UI task ---- */
static void deliver_slot(m17l_apps_t *a, const m17l_apps_slot_t *s, uint32_t now)
{
    if (a->stream_open && s->src != a->stream_src) {
        m17l_msgr_rx_end(&a->msgr);
    }
    a->stream_open = true;
    a->stream_src = s->src;
    a->last_slot_ms = now;
    m17l_lt_voice_frame(&a->lt, s->lost != 0);
    m17l_msgr_rx_slot(&a->msgr, s->src, s->dst, s->data, s->lost != 0);
}

static void deliver_pkt(m17l_apps_t *a, const m17l_apps_pkt_t *p, uint32_t now)
{
    if (p->type == 0x05) {
        char text[M17L_APPS_PKT_MAX + 1];
        size_t n = p->len;
        memcpy(text, p->data, n);
        text[n] = '\0';         /* the SMS's own NUL, if any, ends it earlier */
        m17l_msgr_rx_sms(&a->msgr, p->src, p->dst, text);
        a->dirty = true;
        return;
    }
    m17l_vd_msg_t m;
    if (m17l_vd_decode(p->data, p->len, &m) > 0 && (m.type == M17L_VD_LINKTEST || m.type == M17L_VD_ECHO)) {
        int16_t rssi = a->ops.rssi != NULL ? a->ops.rssi(a->ops.ctx) : (int16_t)M17L_LT_NO_RSSI;
        m17l_lt_rx(&a->lt, p->src, (m.flags & M17L_VD_F_DST) ? m.dst : p->dst, &m, rssi, INT32_MIN, now);
        return;
    }
    if (m17l_msgr_rx_packet(&a->msgr, p->src, p->dst, p->data, p->len))
        a->dirty = true;
}

void m17l_apps_flush(m17l_apps_t *a)
{
#if !M17L_APPS_NO_PERSIST
    if (!a->dirty || a->ops.save == NULL)
        return;
    static uint8_t img[IMG_MAX];
    size_t n = m17l_msgr_save(&a->msgr, img, sizeof img);
    if (n != 0 && a->ops.save(a->ops.ctx, img, n))
        a->c.saves++;
    else
        a->c.save_fail++;
#endif
    a->dirty = false;
}

void m17l_apps_poll(m17l_apps_t *a)
{
    uint32_t now = a_now(a);

    while (a->slot_tail != a->slot_head) {
        BARRIER();
        m17l_apps_slot_t s = a->slot_ring[a->slot_tail % M17L_APPS_SLOT_RING];
        BARRIER();
        a->slot_tail = (uint8_t)(a->slot_tail + 1);
        deliver_slot(a, &s, now);
    }
    if (a->stream_open && (uint32_t)(now - a->last_slot_ms) > M17L_APPS_STREAM_GAP_MS) {
        m17l_msgr_rx_end(&a->msgr);
        a->stream_open = false;
    }
    while (a->pkt_tail != a->pkt_head) {
        BARRIER();
        m17l_apps_pkt_t *p = &a->pkt_ring[a->pkt_tail % M17L_APPS_PKT_RING];
        deliver_pkt(a, p, now);
        BARRIER();
        a->pkt_tail = (uint8_t)(a->pkt_tail + 1);
    }
    uint32_t tok;
    bool sent;
    if (a->ops.packet_result != NULL && a->ops.packet_result(a->ops.ctx, &tok, &sent)) {
        m17l_msgr_tx_result(&a->msgr, tok, sent);     /* a failure's reason: the msgr asks a_why */
        a->dirty = true;
    }
    /* the operator's own 1600 voice transmission began: opt-in reports ride on it */
    bool vtx = a->ops.voice_tx_1600 != NULL && a->ops.voice_tx_1600(a->ops.ctx);
    if (vtx && !a->in_voice_tx)
        m17l_msgr_voice_tx_start(&a->msgr);
    a->in_voice_tx = vtx;
    uint32_t before = a->msgr.c.tx_voice_sent;
    m17l_msgr_poll(&a->msgr);
    if (a->msgr.c.tx_voice_sent != before)
        a->dirty = true;
    m17l_lt_tick(&a->lt, now);
    unsigned q = m17l_vd_tx_queued(&a->vtx);     /* sampled each tick: pushes come from this task */
    if (q > a->c.txq_hwm)
        a->c.txq_hwm = (uint8_t)q;
#if M17L_APPS_SCOPE
    m17l_scope_tick(&a->scope, now, a->ops.scope_busy != NULL && a->ops.scope_busy(a->ops.ctx));
#endif
    if (a->dirty) {
        if (a->dirty_ms == 0)
            a->dirty_ms = now | 1u;
        if ((uint32_t)(now - a->dirty_ms) >= SAVE_DELAY_MS) {
            m17l_apps_flush(a);
            a->dirty_ms = 0;
        }
    }
}

/* ---- addresses ---- */
static const char B40[] = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/.";

bool m17l_addr_parse(const char *text, uint64_t *addr)
{
    if (text == NULL)
        return false;
    if (strcmp(text, "ALL") == 0 || strcmp(text, "@ALL") == 0) {
        *addr = BROADCAST;
        return true;
    }
    size_t n = strlen(text);
    if (n == 0 || n > 9)
        return false;
    uint64_t v = 0;
    for (size_t i = n; i-- > 0;) {
        char c = text[i];
        if (c >= 'a' && c <= 'z')
            c = (char)(c - 'a' + 'A');
        const char *p = c != ' ' && c != '\0' ? strchr(B40 + 1, c) : NULL;
        if (p == NULL)
            return false;
        v = v * 40u + (uint64_t)(p - B40);
    }
    *addr = v;
    return v != 0;
}

void m17l_addr_text(uint64_t addr, char out[12])
{
    if (addr == BROADCAST) {
        strcpy(out, "ALL");
        return;
    }
    if (addr == 0 || addr >= 262144000000000ull) {     /* 40^9: beyond base-40 (the hash space) */
        snprintf(out, 12, addr == 0 ? "-" : "#%06lX", (unsigned long)(addr & 0xFFFFFFu));
        return;
    }
    unsigned n = 0;
    while (addr != 0 && n < 9) {
        out[n++] = B40[addr % 40u];
        addr /= 40u;
    }
    out[n] = '\0';
}

size_t m17l_utf8_to_display(const char *utf8, char *out, size_t cap)
{
    size_t n = 0;
    const unsigned char *s = (const unsigned char *)utf8;
    if (cap == 0)
        return 0;
    while (*s != 0 && n + 1 < cap) {
        uint32_t cp;
        unsigned k;
        if (*s < 0x80u)
            cp = *s, k = 1;
        else if ((*s & 0xE0u) == 0xC0u && (s[1] & 0xC0u) == 0x80u)
            cp = ((uint32_t)(*s & 0x1Fu) << 6) | (s[1] & 0x3Fu), k = 2;
        else if ((*s & 0xF0u) == 0xE0u && (s[1] & 0xC0u) == 0x80u && (s[2] & 0xC0u) == 0x80u)
            cp = 0xFFFDu, k = 3;
        else if ((*s & 0xF8u) == 0xF0u && (s[1] & 0xC0u) == 0x80u && (s[2] & 0xC0u) == 0x80u && (s[3] & 0xC0u) == 0x80u)
            cp = 0xFFFDu, k = 4;
        else
            cp = 0xFFFDu, k = 1;
        out[n++] = (char)(cp < 0x20u ? ' ' : (cp < 0x7Fu || (cp >= 0xA0u && cp <= 0xFFu)) ? cp : '?');
        s += k;
    }
    out[n] = '\0';
    return n;
}

/* ---- status ---- */
static void kvu(m17l_kv_fn kv, void *ctx, const char *k, uint32_t v)
{
    char b[12];
    snprintf(b, sizeof b, "%lu", (unsigned long)v);
    kv(ctx, k, b);
}

void m17l_apps_view(const m17l_apps_t *a, m17l_kv_fn kv, void *ctx)
{
    const m17l_msgr_counts_t *c = &a->msgr.c;
    kvu(kv, ctx, "apps.inbox", a->msgr.n_inbox);
    kvu(kv, ctx, "apps.unread", a->msgr.unread);
    kvu(kv, ctx, "apps.sent", a->msgr.n_sent);
    kvu(kv, ctx, "apps.rx_sms", c->rx_sms);
    kvu(kv, ctx, "apps.rx_vd", c->rx_vd);
    kvu(kv, ctx, "apps.rx_dup", c->rx_dup);
    kvu(kv, ctx, "apps.rx_acks", c->rx_acks);
    kvu(kv, ctx, "apps.rx_reports", c->rx_reports);
    kvu(kv, ctx, "apps.tx_packets", c->tx_packets);
    kvu(kv, ctx, "apps.tx_refused", c->tx_refused);
    kvu(kv, ctx, "apps.tx_voice_queued", c->tx_voice_queued);
    kvu(kv, ctx, "apps.tx_voice_sent", c->tx_voice_sent);
    kvu(kv, ctx, "apps.acks_queued", c->tx_acks_queued);
    kvu(kv, ctx, "apps.reports_queued", c->reports_queued);
    kvu(kv, ctx, "apps.vd_crc_fail", a->msgr.rx.crc_fail);
    kvu(kv, ctx, "apps.vd_seq_breaks", a->msgr.rx.seq_breaks);
    kvu(kv, ctx, "apps.vd_lost_breaks", a->msgr.rx.lost_breaks);
    kvu(kv, ctx, "apps.vd_slots_data", a->vtx.slots_data);
    kvu(kv, ctx, "apps.vd_restarts", a->c.tx_restarts);
    kvu(kv, ctx, "apps.slots_in", a->c.slots_in);
    kvu(kv, ctx, "apps.slots_dropped", a->c.slots_dropped);
    kvu(kv, ctx, "apps.pkts_in", a->c.pkts_in);
    kvu(kv, ctx, "apps.pkts_dropped", a->c.pkts_dropped);
    kvu(kv, ctx, "apps.slot_ring_hwm", a->c.slot_hwm);
    kvu(kv, ctx, "apps.pkt_ring_hwm", a->c.pkt_hwm);
    kvu(kv, ctx, "apps.vd_txq_hwm", a->c.txq_hwm);
    kv(ctx, "apps.share_location", a->msgr.set.share_location ? "1" : "0");
    kv(ctx, "apps.share_battery", a->msgr.set.share_battery ? "1" : "0");
    kv(ctx, "apps.receipts", a->msgr.set.receipts ? "1" : "0");
    kv(ctx, "apps.storage", M17L_APPS_NO_PERSIST ? "ram" : a->ops.save != NULL ? "store" : "ram");
    static const char *const lts[] = {"idle", "running", "done", "stopped"};
    kv(ctx, "lt.state", lts[a->lt.state & 3u]);
    kv(ctx, "lt.responder", a->lt.respond ? "1" : "0");
    m17l_lt_report_t r;
    char b[24];
    m17l_lt_report(&a->lt, &r);
    kvu(kv, ctx, "lt.sent", r.sent);
    kvu(kv, ctx, "lt.refused", r.refused);
    kvu(kv, ctx, "lt.received", r.received);
    kvu(kv, ctx, "lt.lost", r.lost);
    kvu(kv, ctx, "lt.dups", r.dups);
    kvu(kv, ctx, "lt.reordered", r.reordered);
    kvu(kv, ctx, "lt.per_ppm", r.per_ppm);
    snprintf(b, sizeof b, "%lu", (unsigned long)(r.bits > 0xFFFFFFFFu ? 0xFFFFFFFFu : r.bits));
    kv(ctx, "lt.bits", b);
    snprintf(b, sizeof b, "%lu", (unsigned long)(r.bit_errors > 0xFFFFFFFFu ? 0xFFFFFFFFu : r.bit_errors));
    kv(ctx, "lt.bit_errors", b);
    kvu(kv, ctx, "lt.goodput_bps", r.goodput_bps);
    if (r.rssi_avg == M17L_LT_NO_RSSI)
        b[0] = '-', b[1] = '\0';
    else
        snprintf(b, sizeof b, "%ld", (long)r.rssi_avg);
    kv(ctx, "lt.rssi_avg", b);
    if (r.ferr_valid)
        snprintf(b, sizeof b, "%ld", (long)r.ferr_avg_hz);
    else
        b[0] = '-', b[1] = '\0';
    kv(ctx, "lt.ferr_hz", b);
    kvu(kv, ctx, "lt.echoes", r.echoes);
    if (r.rtt_valid)
        kvu(kv, ctx, "lt.rtt_avg_ms", r.rtt_avg_ms);
    else
        kv(ctx, "lt.rtt_avg_ms", "-");
    kvu(kv, ctx, "lt.voice_frames", r.voice_frames);
    kvu(kv, ctx, "lt.voice_lost", r.voice_lost);
#if M17L_APPS_SCOPE
    static const char *const sst[] = {"idle", "tune", "settle", "read", "restore"};
    kv(ctx, "scope.state", sst[a->scope.state % 5u]);
    kvu(kv, ctx, "scope.sweeps", a->scope.sweeps);
    kvu(kv, ctx, "scope.last_sweep_ms", a->scope.last_sweep_ms);
#endif
}
