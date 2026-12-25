/* SPDX-License-Identifier: MIT */
#include "m17link_port.h"

#include <string.h>

enum { REC_PAD = 0, REC_LSF = 1, REC_STREAM = 2, REC_PACKET = 3, REC_END = 4 };
#if M17L_RX_EVENT
#define PKT_HDR 38u     /* LSF 30, event id 2, rssi, basis, sample time 4 */
#define SAMPLE_LAG_MS 25u   /* the radio core refreshes its level every 25 ms: a sample can be that much older than its time */
#else
#define PKT_HDR 30u
#endif
#define REC_HDR 3u

#if defined(__GNUC__)
#define BARRIER() __asm__ __volatile__("" ::: "memory")
#else
#define BARRIER() do { } while (0)
#endif

static void lock(m17l_port_t *p) { if (p->ops.lock) p->ops.lock(p->ops.ctx); }
static void unlock(m17l_port_t *p) { if (p->ops.unlock) p->ops.unlock(p->ops.ctx); }
static uint32_t now(m17l_port_t *p) { return p->ops.now_ms ? p->ops.now_ms(p->ops.ctx) : 0; }

/* ---- record ring: every record is contiguous; the producer pads to the end when it would wrap ---- */
static bool ring_push(m17l_port_t *p, uint8_t kind, const uint8_t *a, size_t na, const uint8_t *b, size_t nb)
{
    uint32_t total = (uint32_t)(REC_HDR + na + nb);
    bool ok = false;

    if (total > M17L_RING_BYTES / 2) return false;
    lock(p);
    uint32_t used = p->head - p->tail;
    uint32_t off = p->head % M17L_RING_BYTES;
    uint32_t to_end = M17L_RING_BYTES - off;
    uint32_t pad = to_end < total ? to_end : 0;
    if (used + pad + total <= M17L_RING_BYTES) {
        if (pad >= REC_HDR) {
            p->ring[off] = REC_PAD;
            p->ring[off + 1] = (uint8_t)((pad - REC_HDR) >> 8);
            p->ring[off + 2] = (uint8_t)(pad - REC_HDR);
        }   /* a 1- or 2-byte tail is skipped by the reader without a header */
        off = (p->head + pad) % M17L_RING_BYTES;
        p->ring[off] = kind;
        p->ring[off + 1] = (uint8_t)((na + nb) >> 8);
        p->ring[off + 2] = (uint8_t)(na + nb);
        if (na) memcpy(p->ring + off + REC_HDR, a, na);
        if (nb) memcpy(p->ring + off + REC_HDR + na, b, nb);
        BARRIER();
        p->head += pad + total;
        ok = true;
    } else {
        p->c.ring_drops++;
    }
    unlock(p);
    return ok;
}

/* the next record in place; NULL when empty. *adv: bytes to release after use */
static const uint8_t *ring_peek(m17l_port_t *p, uint8_t *kind, size_t *len, uint32_t *adv)
{
    for (;;) {
        uint32_t used = p->head - p->tail;
        BARRIER();
        if (used == 0) return NULL;
        uint32_t off = p->tail % M17L_RING_BYTES;
        uint32_t to_end = M17L_RING_BYTES - off;
        if (to_end < REC_HDR) { p->tail += to_end; continue; }
        const uint8_t *r = p->ring + off;
        size_t n = ((size_t)r[1] << 8) | r[2];
        if (r[0] == REC_PAD) { p->tail += (uint32_t)(REC_HDR + n); continue; }
        *kind = r[0];
        *len = n;
        *adv = (uint32_t)(REC_HDR + n);
        return r + REC_HDR;
    }
}

static void ring_clear(m17l_port_t *p)
{
    lock(p);
    p->tail = p->head;
    unlock(p);
}

/* ---- TNC HAL ---- */
static uint32_t hal_now(void *ctx) { return now((m17l_port_t *)ctx); }

static void hal_write(void *ctx, const uint8_t *d, size_t n)
{
    m17l_port_t *p = ctx;
    /* Only the port 0 copy of a long RAW packet full of escaped bytes can get here (its port 1 frame always fits) */
#if M17L_TX_WITHDRAW
    if (!p->out_cut && p->out_len + n > sizeof p->out) {
        p->out_cut = true;
        if (d[0] != KISS_FEND || n == 1)        /* not a frame's first piece: take the others back */
            while (p->out_len > p->out_pos && p->out[--p->out_len] != KISS_FEND) { }
    }
#endif
    if (p->out_cut || p->out_len + n > sizeof p->out) { p->out_cut = true; return; }
    memcpy(p->out + p->out_len, d, n);
    p->out_len += n;
}

static uint64_t addr48(const uint8_t *b)
{
    uint64_t v = 0;
    for (int i = 0; i < 6; i++) v = (v << 8) | b[i];
    return v;
}

#define ADDR_RESERVED 0xEE6B28000000ull
#define ADDR_BROADCAST 0xFFFFFFFFFFFFull

/* The TNC already checked: armed, profile allows TX, SRC == own callsign, no encryption, air time. Here: what the
 * radio's packet path can honour. It sends the channel's CAN and META 0, so an LSF asking for anything else is
 * refused rather than silently changed. */
static bool hal_tx_packet(void *ctx, const uint8_t lsf[30], const uint8_t *head, size_t nhead, const uint8_t *data,
                          size_t len)
{
    m17l_port_t *p = ctx;
    uint64_t dst = addr48(lsf);
    uint16_t type = (uint16_t)((lsf[12] << 8) | lsf[13]);
    uint8_t can = (uint8_t)((type >> 7) & 0x0F);
    bool meta_zero = true;

    for (int i = 14; i < 28; i++) meta_zero = meta_zero && lsf[i] == 0;
    if (dst == 0 || (dst >= ADDR_RESERVED && dst != ADDR_BROADCAST) || (type & 0x0001) /* stream */ ||
        (type & 0x0018) /* encryption */ || (type & 0x0800) /* signed */ || can != p->tnc.cfg.can || !meta_zero ||
        nhead + len < 1 || nhead + len > M17L_PACKET_MAX || nhead > 1) {
        p->c.tx_rejected_lsf++;
        return false;
    }
    uint8_t ptype = nhead ? head[0] : data[0];
    const uint8_t *rest = nhead ? data : data + 1;
    size_t nrest = nhead ? len : len - 1;
    if (!p->ops.submit_packet || !p->ops.submit_packet(p->ops.ctx, dst, ptype, rest, nrest)) {
        p->c.tx_refused_radio++;
        return false;
    }
    p->c.tx_submitted++;
    return true;
}

/* The same rules for a stream LSF: the radio builds its own LSF from dst, its callsign, the channel's CAN and the data
 * type, so an LSF asking for anything else (encryption, signature, META, another CAN) is refused, not changed */
static bool hal_stream_begin(void *ctx, const uint8_t lsf[30])
{
    m17l_port_t *p = ctx;
    uint64_t dst = addr48(lsf);
    uint16_t type = (uint16_t)((lsf[12] << 8) | lsf[13]);
    uint8_t can = (uint8_t)((type >> 7) & 0x0F);
    uint8_t dtype = (uint8_t)((type >> 1) & 0x03);
    bool meta_zero = true;

    for (int i = 14; i < 28; i++) meta_zero = meta_zero && lsf[i] == 0;
    if (!p->ops.stream_begin || dst == 0 || (dst >= ADDR_RESERVED && dst != ADDR_BROADCAST) ||
        !(type & 0x0001) || dtype == 0 || (type & 0x0018) || (type & 0x0060) || (type & 0x0800) ||
        (type & 0xF000) || can != p->tnc.cfg.can || !meta_zero) {
        p->c.tx_rejected_lsf++;
        return false;
    }
    if (!p->ops.stream_begin(p->ops.ctx, dst, dtype)) {
        p->c.tx_refused_radio++;
        return false;
    }
    p->c.tx_streams++;
    return true;
}

static bool hal_stream_frame(void *ctx, uint16_t fn, bool eos, const uint8_t payload[16])
{
    m17l_port_t *p = ctx;
    (void)fn;               /* the radio numbers its own frames from 0 */
    if (!p->ops.stream_frame || !p->ops.stream_frame(p->ops.ctx, payload, eos)) return false;
    p->c.tx_stream_frames++;
    return true;
}

static void hal_stream_end(void *ctx, bool aborted)
{
    m17l_port_t *p = ctx;
    if (aborted) p->c.tx_stream_aborts++;
    if (p->ops.stream_end) p->ops.stream_end(p->ops.ctx, aborted);
}

static void hal_radio_status(void *ctx, m17_tnc_radio_t *out)
{
    m17l_port_t *p = ctx;
    p->ops.radio_status(p->ops.ctx, out);
}

#if M17L_ROLE
static size_t hal_device_status(void *ctx, const uint8_t **out)
{
    m17l_port_t *p = ctx;
    return p->ops.device_status(p->ops.ctx, out);
}
#endif

static size_t hal_quick_get(void *ctx, const uint8_t **out)
{
    m17l_port_t *p = ctx;
    return p->ops.quick_get(p->ops.ctx, out);
}

static uint8_t hal_quick_set(void *ctx, const uint8_t *rec, size_t len, uint8_t *seq)
{
    m17l_port_t *p = ctx;
    return p->ops.quick_set(p->ops.ctx, rec, len, seq);
}

static bool hal_confirmed(void *ctx)
{
    m17l_port_t *p = ctx;
    bool c = p->confirmed;
    p->confirmed = false;
    return c;
}

#if M17L_HDRAW
static void hal_hdraw(void *ctx, const uint8_t *payload, size_t len)
{
    m17l_port_t *p = ctx;
#if M17L_TX_WITHDRAW
    /* HDRAW has no numbers: its messages say that somebody is there, and prove nothing (m17_tnc_asked) */
    if (m17_tnc_present(&p->tnc, M17_TNC_PRESENT_MS)) p->tnc.seen_ms = now(p);
#endif
    p->ops.hdraw_feed(p->ops.ctx, payload, len);
}
#endif

#if M17L_TX_WITHDRAW
static bool hal_withdraw(void *ctx)
{
    m17l_port_t *p = ctx;
    return p->ops.withdraw(p->ops.ctx);
}

static uint8_t hal_packet_state(void *ctx)
{
    m17l_port_t *p = ctx;
    return p->ops.packet_state(p->ops.ctx);
}
#endif

#if M17L_ROLE_AUTO
static size_t hal_role_op(void *ctx, uint8_t opcode, const uint8_t *args, const uint8_t **out)
{
    m17l_port_t *p = ctx;
    return p->ops.role_op(p->ops.ctx, opcode, args, out);
}

static bool hal_role_hold(void *ctx)
{
    m17l_port_t *p = ctx;
    return p->ops.role_hold(p->ops.ctx);
}
#endif

void m17l_port_init(m17l_port_t *p, const m17l_ops_t *ops, const m17_tnc_config_t *cfg)
{
    memset(p, 0, sizeof *p);
    p->ops = *ops;
    m17_tnc_hal_t hal = {
        .now_ms = hal_now, .host_write = hal_write, .tx_packet = hal_tx_packet,
        .tx_stream_begin = hal_stream_begin, .tx_stream_frame = hal_stream_frame, .tx_stream_end = hal_stream_end,
        .operator_confirmed = hal_confirmed, .ctx = p,
    };
    m17_tnc_config_t c = *cfg;
    if (!ops->stream_begin || !ops->stream_frame) c.capabilities &= ~M17L_CAP_TX_STREAM;
    if (ops->radio_status) {
        hal.radio_status = hal_radio_status;
        c.capabilities |= M17L_CAP_STATUS_EXT;
    } else {
        c.capabilities &= ~M17L_CAP_STATUS_EXT;
    }
    if (ops->quick_get && ops->quick_set) {
        hal.quick_get = hal_quick_get;
        hal.quick_set = hal_quick_set;
        c.capabilities |= M17L_CAP_QUICK_REPLIES;
    } else {
        c.capabilities &= ~M17L_CAP_QUICK_REPLIES;
    }
#if M17L_ROLE      /* the device status record is offered only when the binding supplies it */
    c.capabilities &= ~M17L_CAP_DEVICE_STATUS;
    if (ops->device_status) {
        hal.device_status = hal_device_status;
        c.capabilities |= M17L_CAP_DEVICE_STATUS;
    }
#endif
#if M17L_GW_META   /* without it the binding never claims the bit: no code in images built as before */
    c.capabilities &= ~M17L_CAP_GATEWAY_META;
    if (ops->radio_status && ops->rx_rssi) c.capabilities |= M17L_CAP_GATEWAY_META;
#endif
#if M17L_RX_EVENT
    c.capabilities &= ~M17L_CAP_RX_EVENT;
    if ((c.capabilities & M17L_CAP_GATEWAY_META) && ops->rx_sample) c.capabilities |= M17L_CAP_RX_EVENT;
#endif
#if M17L_RX_HOLD
    c.capabilities |= M17L_CAP_SESSION_HOLD;
#endif
#if M17L_HDRAW
    c.capabilities &= ~M17L_CAP_HDRAW;
    if (ops->hdraw_feed && ops->hdraw_next && ops->hdraw_stop) {
        hal.hdraw = hal_hdraw;
        c.capabilities |= M17L_CAP_HDRAW;
    }
#endif
#if M17L_TX_WITHDRAW
    if (ops->withdraw) hal.tx_withdraw = hal_withdraw;
    if (ops->packet_state) hal.packet_state = hal_packet_state;
#endif
#if M17L_ROLE_AUTO
    c.capabilities &= ~M17L_CAP_ROLE_AUTO;
    if (ops->role_op && ops->role_hold) {
        hal.role_op = hal_role_op;
        hal.role_hold = hal_role_hold;
        c.capabilities |= M17L_CAP_ROLE_AUTO;
    } else {
        c.capabilities &= ~M17L_CAP_IDENT;
    }
#endif
#if defined(M17L_RELIABLE) && M17L_RELIABLE   /* CONFIG_M17LINK_RELIABLE: other images never claim the bit */
    c.capabilities |= M17L_CAP_RELIABLE;
#endif
    m17_tnc_init(&p->tnc, &hal, &c);
    if (p->ops.station) {
        uint64_t own = 0; uint8_t can = 0;
        p->ops.station(p->ops.ctx, &own, &can, &p->generation);
        m17_tnc_set_station(&p->tnc, own, can);
    }
}

/* ---- producer side ---- */
bool m17l_port_session(const m17l_port_t *p) { return p->session; }

#if M17L_ROLE
/* LSF bytes 6..11 are the source, big-endian. Called before the session test: the screen shows what was heard even
 * with no host on the cable */
static void note_rx(m17l_port_t *p, const uint8_t lsf[30])
{
    uint64_t s = 0;
    for (unsigned i = 6; i < 12; i++) s = (s << 8) | lsf[i];
    p->last_rx_seq++;
    p->last_rx_lo = (uint32_t)s;
    p->last_rx_hi = (uint32_t)(s >> 32);
    p->last_rx_at = now(p);
    p->last_rx_seq++;
}

/* a VD receipt (type 6) addressed to our station: magic, flags, id, [dst], len, acked_id:u16 result:u8, crc (M17LINK_VD.md 1) */
static void note_rx_ack(m17l_port_t *p, const uint8_t lsf[30], const uint8_t *td, size_t len)
{
    if (len < 1 + 5 + 1 + 3 + 2 || td[0] != 0x00 || td[1] != 0xD1 || td[2] != 6) return;
    const uint8_t *m = td + 1;
    size_t n = len - 1, off = 5;
    if (m[2] & 2u) off += 6;                               /* DST follows the id */
    if (n < off + 1 + 3 + 2 || m[off] != 3) return;
    if (m17kiss_crc16(m, off + 1 + 3 + 2) != 0) return;    /* the whole message including its CRC checks to zero */
    uint64_t dst = 0, src = 0;
    for (unsigned i = 0; i < 6; i++) { dst = (dst << 8) | lsf[i]; src = (src << 8) | lsf[6 + i]; }
    if (dst != p->tnc.cfg.own_src) return;                 /* only receipts for this radio's station */
    p->rxack_seq++;
    p->rxack_lo = (uint32_t)src;
    p->rxack_hi = (uint32_t)(src >> 32);
    p->rxack_at = now(p);
    p->rxack_id = (uint16_t)((m[off + 1] << 8) | m[off + 2]);
    p->rxack_result = m[off + 3];
    p->rxack_seq++;
}

bool m17l_port_last_rx_ack(const m17l_port_t *p, uint64_t *src, uint16_t *acked_id, uint8_t *result, uint32_t *at_ms)
{
    for (unsigned tries = 0; tries < 4; tries++) {
        uint32_t a = p->rxack_seq;
        if (a == 0) return false;
        uint32_t lo = p->rxack_lo, hi = p->rxack_hi, at = p->rxack_at;
        uint16_t id = p->rxack_id;
        uint8_t r = p->rxack_result;
        if ((a & 1u) == 0 && a == p->rxack_seq) {
            *src = ((uint64_t)hi << 32) | lo;
            *acked_id = id;
            *result = r;
            *at_ms = at;
            return true;
        }
    }
    return false;
}

bool m17l_port_last_rx(const m17l_port_t *p, uint64_t *src, uint32_t *at_ms)
{
    for (unsigned tries = 0; tries < 4; tries++) {
        uint32_t a = p->last_rx_seq;
        if (a == 0) return false;
        uint32_t lo = p->last_rx_lo, hi = p->last_rx_hi, at = p->last_rx_at;
        if ((a & 1u) == 0 && a == p->last_rx_seq) {
            *src = ((uint64_t)hi << 32) | lo;
            *at_ms = at;
            return true;
        }
    }
    return false;
}

uint32_t m17l_port_caps(const m17l_port_t *p) { return p->tnc.cfg.capabilities; }
#endif

void m17l_port_rx_lsf(m17l_port_t *p, const uint8_t lsf[30])
{
#if M17L_ROLE
    note_rx(p, lsf);
#endif
    if (!p->session) { p->c.no_session_drops++; return; }
#if M17L_RX_HOLD
    p->rx_seen_ms = now(p);
    if (m17kiss_lsf_is_stream(lsf)) p->rx_call = true;
#endif
#if M17L_GW_META
    p->st_errs = 0;
    p->st_frames = 0;
#endif
    if (ring_push(p, REC_LSF, lsf, 30, NULL, 0)) p->c.rx_lsf++;
}

void m17l_port_rx_stream(m17l_port_t *p, uint8_t lich_cnt, const uint8_t chunk[5], uint16_t fn_raw,
                         const uint8_t payload[16], int errs, bool lich_bad)
{
    if (!p->session) { p->c.no_session_drops++; return; }
#if M17L_RX_HOLD
    p->rx_seen_ms = now(p);     /* a frame not forwarded still says the stream goes on */
#endif
#if M17L_GW_META
    /* every frame counts for the quality, a frame not forwarded as the worst trusted one */
    bool bad = errs < 0 || errs > M17L_TRUST_MAX_ERRS || lich_bad;
    p->st_errs += bad ? (uint32_t)M17L_TRUST_MAX_ERRS : (uint32_t)errs;
    if (p->st_frames < UINT16_MAX) p->st_frames++;
#endif
    /* A stream frame has no CRC (spec 2.2.0): the host gets it only when the LICH decoded and the convolutional
     * decoder corrected few bits. The host still sees gaps through the frame number. */
    if (errs < 0 || errs > M17L_TRUST_MAX_ERRS || lich_bad || lich_cnt > 5) { p->c.untrusted_drops++; return; }
    uint8_t r[24];
    memcpy(r, chunk, 5);
    r[5] = (uint8_t)(lich_cnt << 5);
    r[6] = (uint8_t)(fn_raw >> 8);
    r[7] = (uint8_t)fn_raw;
    memcpy(r + 8, payload, 16);
    if (ring_push(p, REC_STREAM, r, sizeof r, NULL, 0)) p->c.rx_stream++;
}

void m17l_port_rx_packet(m17l_port_t *p, const uint8_t lsf[30], const uint8_t *type_and_data, size_t len)
{
#if M17L_ROLE
    note_rx(p, lsf);
    if (len <= M17L_PACKET_MAX) note_rx_ack(p, lsf, type_and_data, len);
#endif
    if (!p->session) { p->c.no_session_drops++; return; }
    if (len == 0 || len > M17L_PACKET_MAX) return;
#if M17L_RX_HOLD
    p->rx_seen_ms = now(p);     /* not a call, but a quiet host still gets it (M17L_HOLD_DRAIN_MS) */
#endif
#if M17L_RX_EVENT
    /* The event id and the measurement are fixed here, where the packet is: later the radio may already hear another
     * one. A packet the ring drops still uses its id, so the next one never takes it over */
    uint8_t h[PKT_HDR];
    uint32_t at = 0;
    int8_t rssi = (int8_t)M17L_META_RSSI_UNKNOWN;
    uint8_t basis = M17L_RSSI_UNKNOWN;
    uint16_t id = ++p->rx_event;
    /* LSF and packet frames, 40 ms each: a level sampled before them belongs to something else */
    uint32_t span = ((uint32_t)(len + 2u + 24u) / 25u + 1u) * M17_TNC_FRAME_MS - SAMPLE_LAG_MS;
    if (!p->ops.rx_sample || !p->ops.rx_sample(p->ops.ctx, &rssi, &basis, &at) || (uint32_t)(now(p) - at) > span ||
        rssi == (int8_t)M17L_META_RSSI_UNKNOWN || basis == M17L_RSSI_UNKNOWN || basis > M17L_RSSI_CALIBRATED) {
        rssi = (int8_t)M17L_META_RSSI_UNKNOWN;
        basis = M17L_RSSI_UNKNOWN;
    }
    memcpy(h, lsf, 30);
    h[30] = (uint8_t)(id >> 8);
    h[31] = (uint8_t)id;
    h[32] = (uint8_t)rssi;
    h[33] = basis;
    memcpy(h + 34, &at, 4);
    if (ring_push(p, REC_PACKET, h, sizeof h, type_and_data, len)) p->c.rx_packets++;
#else
    if (ring_push(p, REC_PACKET, lsf, 30, type_and_data, len)) p->c.rx_packets++;
#endif
}

void m17l_port_rx_end(m17l_port_t *p)
{
    if (!p->session) return;
#if M17L_RX_HOLD
    p->rx_seen_ms = now(p);
    p->rx_call = false;
#endif
#if M17L_GW_META
    /* RX_META quality: 100 with no corrections, 0 at the trust limit on average; unknown without frames */
    uint8_t q = M17L_META_QUALITY_UNKNOWN;
    if (p->st_frames) {
        uint32_t loss = p->st_errs * 100u / ((uint32_t)p->st_frames * M17L_TRUST_MAX_ERRS);
        q = (uint8_t)(loss >= 100u ? 0u : 100u - loss);
    }
    p->st_errs = 0;
    p->st_frames = 0;
    if (ring_push(p, REC_END, &q, 1, NULL, 0)) p->c.rx_end++;
#else
    if (ring_push(p, REC_END, NULL, 0, NULL, 0)) p->c.rx_end++;
#endif
}

/* ---- host link task ---- */
#if M17L_TX_WITHDRAW
/* a frame that did not fit has been left out whole (hal_write); the next one may fit again */
static void uncut(m17l_port_t *p)
{
    if (!p->out_cut) return;
    p->out_cut = false;
    p->c.ring_drops++;
}
#endif

void m17l_port_feed(m17l_port_t *p, const uint8_t *buf, size_t len)
{
    m17_tnc_host_bytes(&p->tnc, buf, len);
#if M17L_TX_WITHDRAW
    uncut(p);
#endif
    if (p->tnc.c.frames_in != p->last_frames_in) {
        p->last_frames_in = p->tnc.c.frames_in;
        p->last_host_ms = now(p);
#if M17L_TX_WITHDRAW
        p->own_ms = p->last_host_ms;
#endif
        p->session = true;
#if M17L_RX_HOLD
        p->held = false;
#endif
    }
}

bool m17l_port_in_frame(const m17l_port_t *p)
{
    return p->tnc.dec.in_frame;
}

#if M17L_GW_META
static uint8_t lsf_can(const uint8_t *lsf) { return (uint8_t)((((lsf[12] << 8) | lsf[13]) >> 7) & 0x0F); }

/* RX_META for the record just staged: sent once the staging buffer has drained, so it never shares it */
static void meta_later(m17l_port_t *p, uint8_t kind, uint8_t ref, uint8_t quality, uint8_t can, uint8_t flags)
{
    if (!m17_tnc_meta_wanted(&p->tnc)) return;
    int8_t rssi = p->ops.rx_rssi ? p->ops.rx_rssi(p->ops.ctx) : (int8_t)M17L_META_RSSI_UNKNOWN;
    uint8_t m[6] = {kind, ref, (uint8_t)rssi, quality, can, flags};
    memcpy(p->meta, m, sizeof m);
    p->meta_pending = true;
#if M17L_RX_EVENT
    p->meta_ev = false;
#endif
}

/* M17Link VD (docs/protocol/M17LINK_VD.md): a RAW packet whose payload starts with magic 0xD1 and type 2 */
static bool is_location_vd(const uint8_t *td, size_t n) { return n >= 3 && td[0] == 0x00 && td[1] == 0xD1 && td[2] == 2; }
#endif

static void emit_record(m17l_port_t *p, uint8_t kind, const uint8_t *d, size_t n)
{
    switch (kind) {
    case REC_LSF:
        if (n != 30) break;
        m17_tnc_rx_lsf(&p->tnc, d);
#if M17L_GW_META
        if (m17kiss_lsf_is_stream(d)) {
            p->in_stream = true;
            p->stream_can = lsf_can(d);
            meta_later(p, M17L_META_STREAM_START, ++p->stream_ref, M17L_META_QUALITY_UNKNOWN, p->stream_can,
                       M17L_META_CRC_OK);
        }
#endif
        break;
    case REC_STREAM: if (n == 24) m17_tnc_rx_stream(&p->tnc, d, (uint16_t)((d[6] << 8) | d[7]), d + 8); break;
    case REC_PACKET:
        if (n <= PKT_HDR) break;
#if M17L_RX_EVENT
        if (m17_tnc_event_wanted(&p->tnc)) {
            const uint8_t *td = d + PKT_HDR;
            p->ev.event = (uint16_t)((d[30] << 8) | d[31]);
            p->ev.pkt_crc = m17kiss_crc16(td, n - PKT_HDR);
            p->ev.lsf_crc = (uint16_t)((d[28] << 8) | d[29]);
            p->ev.basis = d[33];
            memcpy(&p->ev_at, d + 34, 4);
            m17_tnc_rx_packet_ev(&p->tnc, d, td, n - PKT_HDR, p->ev.event);
            p->meta[1] = ++p->pkt_ref;
            p->meta[2] = d[32];
            p->meta[4] = lsf_can(d);
            p->meta[5] = (uint8_t)(M17L_META_CRC_OK | (is_location_vd(td, n - PKT_HDR) ? M17L_META_LOCATION_VD : 0));
            p->meta_ev = p->meta_pending = true;
            break;
        }
#endif
        m17_tnc_rx_packet(&p->tnc, d, d + PKT_HDR, n - PKT_HDR);
#if M17L_GW_META
        /* the radio forwards a packet only after its CRC checked (m17_air.c) */
        meta_later(p, M17L_META_PACKET, ++p->pkt_ref, M17L_META_QUALITY_UNKNOWN, lsf_can(d),
                   (uint8_t)(M17L_META_CRC_OK | (is_location_vd(d + PKT_HDR, n - PKT_HDR) ? M17L_META_LOCATION_VD : 0)));
#endif
        break;
    case REC_END:
        m17_tnc_rx_lost(&p->tnc);
#if M17L_GW_META
        if (p->in_stream) {
            p->in_stream = false;
            meta_later(p, M17L_META_STREAM_END, p->stream_ref, n == 1 ? d[0] : M17L_META_QUALITY_UNKNOWN,
                       p->stream_can, 0);
        }
#endif
        break;
    default: break;
    }
}

size_t m17l_port_output(m17l_port_t *p, uint8_t *buf, size_t max)
{
    size_t n = 0;
    while (n < max) {
        if (p->out_pos < p->out_len) {
            size_t k = p->out_len - p->out_pos;
            if (k > max - n) k = max - n;
            memcpy(buf + n, p->out + p->out_pos, k);
            p->out_pos += k;
            n += k;
            continue;
        }
        p->out_pos = p->out_len = 0;
        if (!p->session) break;
#if M17L_GW_META
        if (p->meta_pending) {
            p->meta_pending = false;
#if M17L_RX_EVENT
            if (p->meta_ev) {
                uint32_t age = now(p) - p->ev_at;
                p->ev.age_ms = p->ev.basis == M17L_RSSI_UNKNOWN ? M17L_META_AGE_UNKNOWN : age > 0xFFFEu ? 0xFFFEu : (uint16_t)age;
                m17_tnc_rx_meta_ev(&p->tnc, p->meta[1], (int8_t)p->meta[2], p->meta[4], p->meta[5], &p->ev);
                continue;
            }
#endif
            m17_tnc_rx_meta(&p->tnc, p->meta[0], p->meta[1], (int8_t)p->meta[2], p->meta[3], p->meta[4], p->meta[5]);
            continue;
        }
#endif
        uint8_t kind; size_t len; uint32_t adv;
        const uint8_t *r = ring_peek(p, &kind, &len, &adv);
#if M17L_HDRAW
        if (!r && p->ops.hdraw_next) {
            p->out_len = p->ops.hdraw_next(p->ops.ctx, p->out, sizeof p->out);
            if (p->out_len) continue;
        }
#endif
        if (!r) break;
        emit_record(p, kind, r, len);
#if M17L_TX_WITHDRAW
        uncut(p);
#else
        if (p->out_cut) {       /* leave the last frame out whole: the host could not tell a cut one from a shorter packet */
            while (p->out_len && p->out[--p->out_len] != KISS_FEND) { }
            p->out_cut = false;
            p->c.ring_drops++;
        }
#endif
        BARRIER();
        lock(p);
        p->tail += adv;
        unlock(p);
    }
    return n;
}

#if M17L_RX_HOLD
bool m17l_port_held(const m17l_port_t *p) { return p->session && p->held; }

/* The host has been quiet for M17L_SESSION_MS: keep the session open for a reception it has not had in full. A stream
 * holds it while frames keep coming, an unread packet until it reaches the host. A held session then ends
 * M17L_HOLD_DRAIN_MS after the last record: time for the end of the call to reach the host and for the host to speak
 * again, which keeps the session (and its role) without a new GET_INFO. Never past M17L_HOLD_MAX_MS */
static bool hold_rx(const m17l_port_t *p, uint32_t t)
{
    if ((uint32_t)(t - p->last_host_ms) > M17L_SESSION_MS + M17L_HOLD_MAX_MS) return false;
#if M17L_HDRAW_HOLD
    if (p->ops.hdraw_held && p->ops.hdraw_held(p->ops.ctx)) return true;
#endif
    int32_t d = (int32_t)(t - p->rx_seen_ms);      /* the receiver task may have stamped it after t was read */
    uint32_t since = d < 0 ? 0u : (uint32_t)d;
    if (p->rx_call && since <= M17L_HOLD_GAP_MS) return true;
    if (p->held) return since <= M17L_HOLD_DRAIN_MS;
    bool pending = p->head != p->tail || p->out_pos < p->out_len;
#if M17L_GW_META
    pending = pending || p->meta_pending;
#endif
    return pending && since <= M17L_HOLD_DRAIN_MS;
}
#endif

#if M17L_TX_WITHDRAW
static bool host_must_wait(m17l_port_t *p)
{
#if M17L_HDRAW_HOLD
    if (p->ops.hdraw_held && p->ops.hdraw_held(p->ops.ctx)) return true;
#endif
#if M17L_RX_HOLD
    return p->rx_call && (uint32_t)(now(p) - p->rx_seen_ms) <= M17L_HOLD_GAP_MS;
#else
    return false;
#endif
}
#endif

void m17l_port_poll(m17l_port_t *p)
{
    uint32_t t = now(p);
    if (p->ops.station) {
        uint64_t own = 0; uint8_t can = 0; uint32_t gen = 0;
        p->ops.station(p->ops.ctx, &own, &can, &gen);
        if (gen != p->generation) {          /* channel, zone or codeplug changed: arming was for the old one */
            p->generation = gen;
            m17l_port_disarm(p);
        }
        m17_tnc_set_station(&p->tnc, own, can);
    }
    m17_tnc_poll(&p->tnc);
#if M17L_TX_WITHDRAW
    /* the computer keeps silent while the radio hands a call over: that silence says nothing about it */
    if (host_must_wait(p)) {
        if (m17_tnc_present(&p->tnc, M17_TNC_PRESENT_MS)) p->tnc.seen_ms = t;
        p->own_ms = t;
    }
#endif
    p->confirm_request = p->tnc.arm_pending;
    if (!p->confirm_request) p->confirmed = false;
    if (p->session && (uint32_t)(t - p->last_host_ms) > M17L_SESSION_MS) {
#if M17L_RX_HOLD
        if (hold_rx(p, t)) {
            if (!p->held) {
                p->held = true;
                p->c.session_holds++;
                m17l_port_disarm(p);         /* TX rights lapse as without the hold: only RX is held */
            }
            return;
        }
        p->held = false;
        p->rx_call = false;
#endif
        p->session = false;                  /* host gone: stop queueing RX, and drop TX rights */
#if M17L_HDRAW
        if (p->ops.hdraw_stop) p->ops.hdraw_stop(p->ops.ctx);
#endif
        ring_clear(p);
#if M17L_GW_META
        if (p->tnc.host_role != M17L_ROLE_NONE) p->c.host_role_lost++;   /* the radio acknowledges again, at once */
        p->tnc.host_role = M17L_ROLE_NONE;   /* a new host declares itself again */
        p->in_stream = p->meta_pending = false;
#endif
#if M17L_RX_EVENT
        p->tnc.rx_event = false;
#endif
        m17l_port_disarm(p);
    }
}

bool m17l_port_confirm_pending(const m17l_port_t *p) { return p->confirm_request; }

void m17l_port_confirm(m17l_port_t *p, bool allow)
{
    if (!p->tnc.arm_pending) return;
    if (allow) p->confirmed = true;     /* consumed by the TNC's next poll */
    else m17l_port_disarm(p);
}

void m17l_port_disarm(m17l_port_t *p)
{
    m17_tnc_disarm(&p->tnc);
    p->confirm_request = false;
    p->confirmed = false;
}

void m17l_port_abort(m17l_port_t *p) { m17_tnc_abort(&p->tnc); }
bool m17l_port_armed(const m17l_port_t *p) { return p->tnc.armed; }
#if M17L_TX_WITHDRAW
uint32_t m17l_port_given_ms(const m17l_port_t *p)
{
#if M17L_RX_HOLD
    return p->rx_seen_ms;
#else
    (void)p;
    return 0;
#endif
}
#endif
#if M17L_GW_META
uint8_t m17l_port_host_role(const m17l_port_t *p) { return p->session ? p->tnc.host_role : M17L_ROLE_NONE; }
#if M17L_TX_WITHDRAW
bool m17l_port_host_acks(const m17l_port_t *p)
{
#if M17L_ROLE_AUTO
    if (p->ops.role_hold != NULL && p->ops.role_hold(p->ops.ctx)) return false;     /* after the operator's PTT it is refused (13): it cannot answer */
#endif
    return m17l_port_host_role(p) == M17L_ROLE_GATEWAY && (uint32_t)(p->ops.now_ms(p->ops.ctx) - p->own_ms) <= M17L_OWNER_MS;
}
#endif
#endif
