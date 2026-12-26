/* SPDX-License-Identifier: MIT */
#include "m17_tnc.h"

#include <string.h>

/* ---- host output: escape on the fly through a small stack buffer -------- */
static void out_frame3(m17_tnc_t *t, uint8_t port, uint8_t cmd, const uint8_t *a, size_t na,
                       const uint8_t *b, size_t nb, const uint8_t *c, size_t nc)
{
    uint8_t buf[64];
    size_t n = 0;
#define FLUSH() do { t->hal.host_write(t->hal.ctx, buf, n); n = 0; } while (0)
#define PUTB(x) do { if (n + 2 > sizeof buf) FLUSH(); uint8_t v_ = (uint8_t)(x); \
        if (v_ == KISS_FEND) { buf[n++] = KISS_FESC; buf[n++] = KISS_TFEND; } \
        else if (v_ == KISS_FESC) { buf[n++] = KISS_FESC; buf[n++] = KISS_TFESC; } \
        else buf[n++] = v_; } while (0)
    buf[n++] = KISS_FEND;
    PUTB((port << 4) | cmd);
    for (size_t i = 0; i < na; i++) PUTB(a[i]);
    for (size_t i = 0; i < nb; i++) PUTB(b[i]);
    for (size_t i = 0; i < nc; i++) PUTB(c[i]);
    if (n + 1 > sizeof buf) FLUSH();
    buf[n++] = KISS_FEND;
    FLUSH();
#undef PUTB
#undef FLUSH
}

static void out_frame(m17_tnc_t *t, uint8_t port, uint8_t cmd, const uint8_t *a, size_t na,
                      const uint8_t *b, size_t nb)
{
    out_frame3(t, port, cmd, a, na, b, nb, NULL, 0);
}

static void ctl_reply(m17_tnc_t *t, const m17l_ctl_t *req, const uint8_t *args, size_t len)
{
    uint8_t hdr[M17L_CTL_HDR];
    m17l_ctl_build((uint8_t)(req->opcode | M17L_CTL_RESPONSE), req->seq, NULL, 0, hdr, sizeof hdr);
    out_frame(t, 0, KISS_CMD_SETHARDWARE, hdr, sizeof hdr, args, len);
}

static void ctl_error(m17_tnc_t *t, const m17l_ctl_t *req, uint8_t code)
{
    uint8_t hdr[M17L_CTL_HDR], args[2] = {req->opcode, code};
    m17l_ctl_build(M17L_OP_ERROR | M17L_CTL_RESPONSE, req->seq, NULL, 0, hdr, sizeof hdr);
    out_frame(t, 0, KISS_CMD_SETHARDWARE, hdr, sizeof hdr, args, 2);
}

static void put_u32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v; }

static uint64_t lsf_src(const uint8_t *lsf)
{
    uint64_t v = 0;
    for (int i = 6; i < 12; i++) v = (v << 8) | lsf[i];
    return v;
}

void m17_tnc_init(m17_tnc_t *t, const m17_tnc_hal_t *hal, const m17_tnc_config_t *cfg)
{
    memset(t, 0, sizeof *t);
    t->hal = *hal;
    t->cfg = *cfg;
    kiss_decoder_init(&t->dec);
    t->state = M17_TNC_IDLE;
    t->armed = false;          /* safe default: never transmits after power-up */
}

static bool tx_capable(const m17_tnc_t *t)
{
    return (t->cfg.capabilities & (M17L_CAP_TX_STREAM | M17L_CAP_TX_PACKET)) != 0;
}

/* ---- status extension (CR-003..006): what became of the latest host TX ---- */
static void radio_get(const m17_tnc_t *t, m17_tnc_radio_t *r)
{
    memset(r, 0, sizeof *r);
    if (t->hal.radio_status) t->hal.radio_status(t->hal.ctx, r);
}

/* v2's shared fields (kept as they were) */
static void set_result(m17_tnc_t *t, uint8_t result, uint8_t refusal)
{
    t->last_result = result;
    if (refusal != M17_TNC_REFUSE_NONE) t->last_refusal = refusal;
    t->result_seq++;
}

/* TX_STREAM_BUSY: a stream LSF while another stream is still on air. It is refused (v2 fields as before) but opens
 * no transaction, so the stream on air keeps its id and its result */
typedef enum { TX_PACKET, TX_STREAM, TX_STREAM_BUSY } tx_kind_t;

/* v3: the outcome of the current stream (stream_id) or of a new packet transaction */
static void stream_result(m17_tnc_t *t, uint8_t result, uint8_t refusal)
{
    set_result(t, result, refusal);
    t->stream_result = result;
    t->stream_refusal = refusal;
}

static void packet_result(m17_tnc_t *t, uint8_t result, uint8_t refusal)
{
    set_result(t, result, refusal);
    t->packet_id++;
    t->packet_any = true;
    t->packet_result = result;
    t->packet_refusal = refusal;
    t->packet_vd_type = t->pend_vd_type;      /* the identity of the packet this result is for */
    t->packet_vd_id = t->pend_vd_id;
    t->pend_vd_type = 0;
    t->pend_vd_id = 0;
}

/* M17Link VD header (M17LINK_VD.md 1): 0xD1, type, flags, id(2). A RAW packet whose data starts so carries a message id */
static void note_vd(m17_tnc_t *t, const uint8_t *head, size_t nhead, const uint8_t *data, size_t len)
{
    const uint8_t *body = nhead ? data : (len ? data + 1 : data);
    size_t n = nhead ? len : (len ? len - 1 : 0);
    uint8_t ptype = nhead ? head[0] : (len ? data[0] : 0xFF);
    t->pend_vd_type = 0;
    t->pend_vd_id = 0;
    if (ptype == 0x00 && n >= 5 && body[0] == 0xD1) {
        t->pend_vd_type = body[1];
        t->pend_vd_id = (uint16_t)((body[3] << 8) | body[4]);
    }
}

/* a new stream transaction (its LSF): its result is NONE until it ends */
static void stream_open_id(m17_tnc_t *t)
{
    t->stream_id++;
    t->stream_result = M17_TNC_RESULT_NONE;
    t->stream_refusal = M17_TNC_REFUSE_NONE;
    t->stream_drops = 0;
}

static void refuse(m17_tnc_t *t, tx_kind_t kind, uint8_t refusal)
{
    t->c.tx_refused++;
    if (kind == TX_STREAM) stream_result(t, M17_TNC_RESULT_REFUSED, refusal);
    else if (kind == TX_PACKET) packet_result(t, M17_TNC_RESULT_REFUSED, refusal);
    else set_result(t, M17_TNC_RESULT_REFUSED, refusal);
}

/* result: what to report for an aborted stream; after the EOS frame (not aborted) the stream drains in the radio and
 * m17_tnc_poll reports its end, or HANDED_OFF when the radio reports none */
static void stream_stop_as(m17_tnc_t *t, bool aborted, bool notify_host, uint8_t result, uint8_t refusal)
{
    if (t->state != M17_TNC_STREAM) return;
    t->state = M17_TNC_IDLE;
    if (aborted) {
        t->c.tx_aborted++;
        stream_result(t, result, refusal);
    } else {
        m17_tnc_radio_t r;
        radio_get(t, &r);
        if (r.valid & M17_TNC_RS_BUSY) {
            t->draining = true;     /* drain_zero_fill: the radio's count when the stream began */
        } else {
            stream_result(t, M17_TNC_RESULT_HANDED_OFF, M17_TNC_REFUSE_NONE);
        }
    }
    if (t->hal.tx_stream_end) t->hal.tx_stream_end(t->hal.ctx, aborted);
    if (notify_host) out_frame(t, M17KISS_PORT_STREAM, KISS_CMD_DATA, NULL, 0, NULL, 0);
}

static void stream_stop(m17_tnc_t *t, bool aborted, bool notify_host)
{
    if (aborted && t->state != M17_TNC_STREAM && t->draining) {
        /* After the EOS frame the radio still airs what it queued (up to its ring). ABORT and disarm stop that too:
         * the host asked for nothing more on air */
        t->draining = false;
        t->c.tx_aborted++;
        stream_result(t, M17_TNC_RESULT_ABORTED, M17_TNC_REFUSE_NONE);
        if (t->hal.tx_stream_end) t->hal.tx_stream_end(t->hal.ctx, true);
        return;
    }
    stream_stop_as(t, aborted, notify_host, M17_TNC_RESULT_ABORTED, M17_TNC_REFUSE_NONE);
}

void m17_tnc_set_station(m17_tnc_t *t, uint64_t own_src, uint8_t can)
{
    if (own_src != t->cfg.own_src) m17_tnc_disarm(t);
    t->cfg.own_src = own_src;
    t->cfg.can = (uint8_t)(can & 0x0F);
}

#if M17L_TX_WITHDRAW
bool m17_tnc_present(const m17_tnc_t *t, uint32_t ms) { return (uint32_t)(t->hal.now_ms(t->hal.ctx) - t->seen_ms) <= ms; }
bool m17_tnc_asked(const m17_tnc_t *t) { return (uint32_t)(t->hal.now_ms(t->hal.ctx) - t->asked_ms) <= M17_TNC_ASKED_MS; }
static void proved(m17_tnc_t *t) { t->seen_ms = t->asked_ms = t->hal.now_ms(t->hal.ctx); }

/* The same packet's result changes, so its id stays. Another one may have been refused since, and that id has its own */
static void packet_becomes(m17_tnc_t *t, uint8_t result, uint8_t refusal)
{
    if (t->pkt_open && t->packet_id != t->open_id) return;
    set_result(t, result, refusal);
    t->packet_result = result;
    t->packet_refusal = refusal;
}

/* tx_bursts: it went on air. tx_refused: it ended without */
static void packet_poll(m17_tnc_t *t)
{
    if (!t->pkt_open) return;
    uint8_t s = t->hal.packet_state(t->hal.ctx), was = t->packet_result;
    if (s == M17_TNC_PKT_WAITS) return;
    if (s <= M17_TNC_PKT_CUT && !t->pkt_aired) {
        t->pkt_aired = true;
        t->c.tx_bursts++;
    }
    if (s == M17_TNC_PKT_ON_AIR) return;
    if (!t->pkt_aired) t->c.tx_refused++;
    if (was != M17_TNC_RESULT_ABORTED || s == M17_TNC_PKT_SENT) {
        m17_tnc_radio_t r;
        radio_get(t, &r);
        packet_becomes(t, s == M17_TNC_PKT_SENT ? M17_TNC_RESULT_SENT : t->pkt_aired ? M17_TNC_RESULT_RADIO_ENDED : M17_TNC_RESULT_REFUSED,
                       t->pkt_aired ? M17_TNC_REFUSE_NONE : s == M17_TNC_PKT_BUSY ? M17_TNC_REFUSE_BUSY_CHANNEL :
                       r.inhibit ? M17_TNC_REFUSE_INHIBIT : M17_TNC_REFUSE_RADIO);
    }
    t->pkt_open = false;
}
#endif

static void withdraw(m17_tnc_t *t)
{
#if M17L_TX_WITHDRAW
    packet_poll(t);
    if (t->hal.tx_withdraw && t->hal.tx_withdraw(t->hal.ctx)) {
        packet_becomes(t, M17_TNC_RESULT_ABORTED, M17_TNC_REFUSE_NONE);
        t->c.tx_aborted++;
    }
#else
    (void)t;
#endif
}

void m17_tnc_abort(m17_tnc_t *t)
{
    stream_stop(t, true, false);
    withdraw(t);
}

void m17_tnc_disarm(m17_tnc_t *t)
{
    t->armed = false;
    t->arm_pending = false;
    stream_stop(t, true, false);
    withdraw(t);
}

/* every TX passes here */
static bool tx_allowed(m17_tnc_t *t, tx_kind_t kind, uint32_t cap, uint32_t duration_ms, const uint8_t *lsf)
{
    m17_tnc_radio_t r;
    radio_get(t, &r);
#if M17L_ROLE_AUTO
    if (t->hal.role_hold && t->hal.role_hold(t->hal.ctx)) { refuse(t, kind, M17_TNC_REFUSE_LOCAL_PTT); return false; }
#endif
    if (!t->armed || !(t->cfg.capabilities & cap) || t->cfg.own_src == 0) {
        refuse(t, kind, !(t->cfg.capabilities & cap) ? M17_TNC_REFUSE_NO_TX_PROFILE :
                  t->cfg.own_src == 0 ? M17_TNC_REFUSE_NOT_M17 : M17_TNC_REFUSE_NOT_ARMED);
        return false;
    }
#if M17L_TX_WITHDRAW
    if (!m17_tnc_asked(t)) { refuse(t, kind, M17_TNC_REFUSE_NOT_ASKED); return false; }
#endif
    if ((r.valid & M17_TNC_RS_INHIBIT) && r.inhibit) {     /* the radio would refuse it anyway: say why now */
        refuse(t, kind, M17_TNC_REFUSE_INHIBIT);
        return false;
    }
    if (lsf && lsf_src(lsf) != t->cfg.own_src) {   /* no transmissions under another callsign */
        t->c.src_mismatch++;
        refuse(t, kind, M17_TNC_REFUSE_SRC_MISMATCH);
        return false;
    }
    if (duration_ms > (uint32_t)t->cfg.max_tx_seconds * 1000u) {
        t->c.max_duration_stops++;
        refuse(t, kind, M17_TNC_REFUSE_MAX_TIME);
        return false;
    }
    return true;
}

static uint32_t packet_ms(size_t type_and_data_len)
{
    uint32_t frames = (uint32_t)((type_and_data_len + 2 + 24) / 25);
    return (frames + 3u) * M17_TNC_FRAME_MS;    /* preamble + LSF + frames + EoT */
}

static void tx_packet(m17_tnc_t *t, const uint8_t lsf[30], const uint8_t *head, size_t nhead,
                      const uint8_t *data, size_t len)
{
#if M17L_TX_WITHDRAW
    packet_poll(t);                          /* the slot may be free again: that packet's end first */
#endif
    note_vd(t, head, nhead, data, len);
    if (!tx_allowed(t, TX_PACKET, M17L_CAP_TX_PACKET, packet_ms(nhead + len), lsf)) return;
    if (t->hal.tx_packet && t->hal.tx_packet(t->hal.ctx, lsf, head, nhead, data, len)) {
#if M17L_TX_WITHDRAW
        t->pkt_open = t->hal.packet_state != NULL;
        t->pkt_aired = false;
        t->c.tx_bursts += !t->pkt_open;
#else
        t->c.tx_bursts++;
#endif
        packet_result(t, M17_TNC_RESULT_PACKET_QUEUED, M17_TNC_REFUSE_NONE);
#if M17L_TX_WITHDRAW
        t->open_id = t->packet_id;
#endif
    } else {
        refuse(t, TX_PACKET, M17_TNC_REFUSE_RADIO);
    }
}

static void on_basic(m17_tnc_t *t, const uint8_t *p, size_t n)
{
    if (n == 0 || n > M17KISS_BASIC_MAX - 1) { t->c.protocol_violations++; return; }
    uint8_t lsf[30];
    static const uint8_t raw = 0x00;                       /* RAW type specifier */
    memset(lsf, 0xFF, 6);                                  /* DST @ALL */
    for (int i = 0; i < 6; i++) lsf[6 + i] = (uint8_t)(t->cfg.own_src >> (40 - 8 * i));
    lsf[12] = (uint8_t)((t->cfg.can & 0x0F) >> 1);         /* CAN in TYPE bits 7..10 */
    lsf[13] = (uint8_t)(((t->cfg.can & 0x01) << 7) | 0x02); /* packet mode, data type "data" */
    memset(lsf + 14, 0, 14);
    uint16_t c = m17kiss_crc16(lsf, 28);
    lsf[28] = (uint8_t)(c >> 8); lsf[29] = (uint8_t)c;
    tx_packet(t, lsf, &raw, 1, p, n);
}

static void on_full(m17_tnc_t *t, const uint8_t *p, size_t n)
{
    if (n < M17KISS_LSF_LEN + 3 || n > M17KISS_FULL_MAX || !m17kiss_lsf_valid(p, M17KISS_LSF_LEN) ||
        m17kiss_lsf_is_stream(p) || m17kiss_crc16(p + 30, n - 30) != 0 || (p[13] & 0x18)) {
        /* (p[13] & 0x18): encryption type bits; this TNC never transmits encrypted packets */
        t->c.protocol_violations++;
        if (n >= M17KISS_LSF_LEN && (p[13] & 0x18)) packet_result(t, M17_TNC_RESULT_REFUSED, M17_TNC_REFUSE_ENCRYPTED);
        return;
    }
    tx_packet(t, p, NULL, 0, p + 30, n - 32);
}

static void on_stream(m17_tnc_t *t, const uint8_t *p, size_t n)
{
    uint32_t now = t->hal.now_ms(t->hal.ctx);
    if (t->state == M17_TNC_IDLE) {
        if (n != M17KISS_LSF_LEN || !m17kiss_lsf_valid(p, n) || !m17kiss_lsf_is_stream(p)) {
            t->c.protocol_violations++;
            return;
        }
        m17_tnc_radio_t r;
        radio_get(t, &r);
        bool busy = t->draining || ((r.valid & M17_TNC_RS_BUSY) && r.busy);   /* the previous one is still on air */
        tx_kind_t kind = busy ? TX_STREAM_BUSY : TX_STREAM;
        if (!busy) stream_open_id(t);            /* this LSF is a new stream transaction, accepted or refused */
        if (!tx_allowed(t, kind, M17L_CAP_TX_STREAM, 0, p)) return;
        if (p[13] & 0x18) {                      /* encryption type bits: the radio would refuse it, say why */
            refuse(t, kind, M17_TNC_REFUSE_ENCRYPTED);
            return;
        }
        if (busy) {
            refuse(t, kind, M17_TNC_REFUSE_STILL_ON_AIR);
            return;
        }
        if (!t->hal.tx_stream_begin || !t->hal.tx_stream_begin(t->hal.ctx, p)) { refuse(t, kind, M17_TNC_REFUSE_RADIO); return; }
        t->drain_zero_fill = r.zero_fill;
        t->state = M17_TNC_STREAM;
        t->stream_start_ms = t->last_frame_ms = now;
        t->stream_frames = 0;
        t->c.tx_bursts++;
        return;
    }
    m17kiss_stream_frame_t f;
    if (!m17kiss_stream_frame_parse(p, n, &f) || (f.crc_present && !f.crc_ok)) {
        t->c.protocol_violations++;          /* corrupted on the cable: do not put it on air */
        return;
    }
    t->last_frame_ms = now;
#if M17L_TX_WITHDRAW
    proved(t);                               /* a stream has no gaps, so this is the program that was allowed to begin it */
#endif
    if ((t->stream_frames + 2u) * M17_TNC_FRAME_MS > (uint32_t)t->cfg.max_tx_seconds * 1000u) {
        t->c.max_duration_stops++;
        stream_stop_as(t, true, true, M17_TNC_RESULT_MAX_TIME, M17_TNC_REFUSE_MAX_TIME);
        return;
    }
    if (!t->hal.tx_stream_frame(t->hal.ctx, f.fn, f.eos, f.payload)) {
        t->c.dropped_host_frames++;          /* modem queue full: host sends too fast */
        /* v2 behaviour kept for v2 hosts (result_seq moves, last_result does not). v3 does not make it a result:
         * it is counted against the stream it belongs to, which still ends with its own result */
        t->last_refusal = M17_TNC_REFUSE_QUEUE_FULL;
        t->result_seq++;
        if (t->stream_drops < 255u) t->stream_drops++;
        return;
    }
    t->stream_frames++;
    if (f.eos) stream_stop(t, false, false);
}

static void on_control(m17_tnc_t *t, const m17l_ctl_t *r)
{
    if (r->opcode & M17L_CTL_RESPONSE) return;
    if (r->version != M17L_CTL_VERSION) { ctl_error(t, r, M17L_ERR_VERSION); return; }
#if M17L_TX_WITHDRAW
    /* The serial port says nothing about who holds it. The sequence number does: a program that starts says GET_INFO, and
     * counts from its own beginning. The operator said yes to the one before */
    uint8_t step = (uint8_t)(r->seq - t->ctl_seq);
    t->ctl_seq = r->seq;
    if (step == 1)
        proved(t);
    else if (step > M17_TNC_SEQ_LOST || (step == 0 ? r->opcode == M17L_OP_GET_INFO : !m17_tnc_present(t, M17_TNC_QUIET_MS))) {
#if M17L_ROLE_AUTO
        t->breaks++;
        t->declared = false;
#endif
        m17_tnc_disarm(t);                   /* 2 to 8 further: some were lost. That costs nothing, and proves nothing */
    }
#endif
#if M17L_RX_EVENT
    uint8_t a[68];               /* GET_INFO with both names at 24 bytes and the features byte */
#else
    uint8_t a[64];
#endif
    switch (r->opcode) {
    case M17L_OP_PING: {
        size_t n = r->args_len > sizeof a ? sizeof a : r->args_len;
        memcpy(a, r->args, n);
        ctl_reply(t, r, a, n);
        return;
    }
    case M17L_OP_GET_INFO: {
        size_t k = 0;
        a[k++] = M17L_CTL_VERSION;
        put_u32(a + k, t->cfg.capabilities); k += 4;
        a[k++] = (uint8_t)(t->cfg.max_tx_seconds >> 8); a[k++] = (uint8_t)t->cfg.max_tx_seconds;
        const char *s[2] = {t->cfg.firmware ? t->cfg.firmware : "", t->cfg.profile ? t->cfg.profile : ""};
        for (int i = 0; i < 2; i++) {
            size_t l = strlen(s[i]); if (l > 24) l = 24;
            a[k++] = (uint8_t)l; memcpy(a + k, s[i], l); k += l;
        }
        if (t->cfg.capabilities & M17L_CAP_STATUS_EXT) {   /* CR-006: the channel's CAN and own address */
            a[k++] = 1;
            a[k++] = (uint8_t)(t->cfg.can & 0x0F);
            for (int i = 0; i < 6; i++) a[k++] = (uint8_t)(t->cfg.own_src >> (40 - 8 * i));
#if M17L_GW_META
            /* F3/F5: an optional first argument is the host's role; gw_ext_version and the role as the radio took it
             * follow the own address (hosts ignore trailing bytes they do not know) */
            if (t->cfg.capabilities & M17L_CAP_GATEWAY_META) {
#if M17L_RX_EVENT
                /* 2.4.1: a host that does not ask gets the frames of older firmware, also right after one that did */
                bool ask = (t->cfg.capabilities & M17L_CAP_RX_EVENT) && r->args_len >= 2;
                t->rx_event = ask && (r->args[1] & M17L_HOST_F_RX_EVENT);
                if (r->args_len >= 1 && !(ask && r->args[0] == M17L_ROLE_KEEP)) t->host_role = r->args[0];
#else
                if (r->args_len >= 1) t->host_role = r->args[0];
#endif
#if M17L_ROLE_AUTO
                if (r->args_len >= 1 && r->args[0] != M17L_ROLE_KEEP) t->declared = r->args[0] == M17L_ROLE_GATEWAY;
#endif
                a[k++] = M17L_GW_EXT_VERSION;
                a[k++] = t->host_role;
#if M17L_RX_EVENT
                if (ask) a[k++] = t->rx_event ? M17L_HOST_F_RX_EVENT : 0;
#endif
            }
#endif
        }
        ctl_reply(t, r, a, k);
        return;
    }
    case M17L_OP_GET_STATUS: {
        a[0] = t->armed; a[1] = t->arm_pending; a[2] = t->state == M17_TNC_STREAM;
        uint32_t v[6] = {t->c.tx_bursts, t->c.tx_refused, t->c.underruns, t->c.dropped_host_frames,
                         t->c.dropped_rx_frames, t->c.protocol_violations};
        for (int i = 0; i < 6; i++) put_u32(a + 3 + 4 * i, v[i]);
        if (!(t->cfg.capabilities & M17L_CAP_STATUS_EXT)) {
            ctl_reply(t, r, a, M17_TNC_STATUS_V1_LEN);
            return;
        }
        /* CR-003..006, appended (a v1 host reads the first 27 bytes): kiss.py parse_status's layout, then v2's */
        m17_tnc_radio_t rs;
        radio_get(t, &rs);
        uint8_t *e = a + M17_TNC_STATUS_V1_LEN, f = 0;
        bool known = (rs.valid & M17_TNC_RS_BUSY) != 0;
        if (t->state == M17_TNC_STREAM || t->draining || (known && rs.busy)) f |= M17_TNC_ST_ON_AIR;
        if (!tx_capable(t) || ((rs.valid & M17_TNC_RS_INHIBIT) && rs.inhibit)) f |= M17_TNC_ST_TX_INHIBIT;
        if ((rs.valid & M17_TNC_RS_CHANNEL) && rs.channel_busy) f |= M17_TNC_ST_CHANNEL_BUSY;
        if ((rs.valid & M17_TNC_RS_CHANNEL) && rs.rx_active) f |= M17_TNC_ST_RX_ACTIVE;
        e[0] = M17_TNC_STATUS_EXT_VERSION;
        e[1] = f;
        put_u32(e + 2, (rs.valid & M17_TNC_RS_ZERO_FILL) ? rs.zero_fill : 0xFFFFFFFFu);
        put_u32(e + 6, t->c.tx_completed);
        e[10] = (uint8_t)(t->cfg.can & 0x0F);
        e[11] = t->last_refusal;
        e[12] = t->last_result;
        e[13] = t->result_seq;
        e[14] = (rs.valid & M17_TNC_RS_QUEUE) ? rs.queued : 0xFF;
        e[15] = (rs.valid & M17_TNC_RS_QUEUE) ? rs.capacity : 0xFF;
        e[16] = rs.valid;
#if M17L_TX_WITHDRAW
        if (t->hal.packet_state) e[16] |= M17_TNC_ST_PACKET_END;
#endif
        /* v3 (S2-B): per-transaction results */
        e[17] = t->stream_id;
        e[18] = t->stream_result;
        e[19] = t->stream_refusal;
        e[20] = t->stream_drops;
        e[21] = t->packet_id;
        e[22] = t->packet_result;
        e[23] = t->packet_refusal;
        ctl_reply(t, r, a, M17_TNC_STATUS_V1_LEN + M17_TNC_STATUS_EXT_LEN);
        return;
    }
    case M17L_OP_TX_DISARM:
        m17_tnc_disarm(t);
        ctl_reply(t, r, NULL, 0);
        return;
    case M17L_OP_TX_ARM_REQUEST:
        if (!tx_capable(t) || t->cfg.own_src == 0) { ctl_error(t, r, M17L_ERR_NOT_ALLOWED); return; }
        t->arm_pending = !t->armed;
        a[0] = t->armed;
        ctl_reply(t, r, a, 1);
        return;
    case M17L_OP_SET_POLARITY:
        if (r->args_len != 2) { ctl_error(t, r, M17L_ERR_BAD_LENGTH); return; }
        if (t->hal.set_polarity) t->hal.set_polarity(t->hal.ctx, r->args[0] != 0, r->args[1] != 0);
        ctl_reply(t, r, NULL, 0);
        return;
    case M17L_OP_ABORT:
#if M17L_TX_WITHDRAW
        m17_tnc_abort(t);
#else
        stream_stop(t, true, false);
#endif
        ctl_reply(t, r, NULL, 0);
        return;
    case M17L_OP_QR_GET: {
        /* the binding copies the snapshot under its lock; the record goes out as the reply's second segment */
        const uint8_t *q = NULL;
        size_t n;
        if (!(t->cfg.capabilities & M17L_CAP_QUICK_REPLIES) || !t->hal.quick_get) break;
        if (r->args_len != 0) { ctl_error(t, r, M17L_ERR_BAD_LENGTH); return; }
        n = t->hal.quick_get(t->hal.ctx, &q);
        if (n == 0 || q == NULL) { ctl_error(t, r, M17L_ERR_BUSY); return; }
        ctl_reply(t, r, q, n);
        return;
    }
    case M17L_OP_GET_DEVICE: {
        /* read only: nothing here changes a role, a right or a counter */
        const uint8_t *d = NULL;
        size_t n;
        if (!(t->cfg.capabilities & M17L_CAP_DEVICE_STATUS) || !t->hal.device_status) break;
        if (r->args_len != 0) { ctl_error(t, r, M17L_ERR_BAD_LENGTH); return; }
        n = t->hal.device_status(t->hal.ctx, &d);
        if (n == 0 || d == NULL) { ctl_error(t, r, M17L_ERR_BUSY); return; }
        ctl_reply(t, r, d, n);
        return;
    }
#if M17L_ROLE_AUTO
    case M17L_OP_ROLE_GET: case M17L_OP_HOST_ATTACH: case M17L_OP_HOST_DETACH: case M17L_OP_IDENT: {
        const uint8_t *d = NULL;
        size_t n = r->opcode == M17L_OP_HOST_ATTACH ? M17L_ATTACH_LEN : r->opcode == M17L_OP_HOST_DETACH ? 4u : 0u;
        if (!(t->cfg.capabilities & (r->opcode == M17L_OP_IDENT ? M17L_CAP_IDENT : M17L_CAP_ROLE_AUTO)) || !t->hal.role_op) break;
        if (r->args_len != n) { ctl_error(t, r, M17L_ERR_BAD_LENGTH); return; }
        n = t->hal.role_op(t->hal.ctx, r->opcode, r->args, &d);
        if (n == 0 || d == NULL) { ctl_error(t, r, M17L_ERR_BUSY); return; }
        ctl_reply(t, r, d, n);
        return;
    }
#endif
    case M17L_OP_QR_SET: {
        /* checked whole before anything is queued; a refused record changes nothing. Status 0 means accepted for
         * applying, not applied: the host reads QR_GET until set_seq matches and set_status says what happened */
        uint8_t seq = 0, st;
        if (!(t->cfg.capabilities & M17L_CAP_QUICK_REPLIES) || !t->hal.quick_set) break;
        if (r->args_len == 0) { ctl_error(t, r, M17L_ERR_BAD_LENGTH); return; }
        st = t->hal.quick_set(t->hal.ctx, r->args, r->args_len, &seq);
        if (st == M17_TNC_QR_BUSY) { ctl_error(t, r, M17L_ERR_BUSY); return; }
        a[0] = st;
        a[1] = st == 0 ? seq : 0;
        ctl_reply(t, r, a, 2);
        return;
    }
    default:
        break;
    }
    ctl_error(t, r, M17L_ERR_UNKNOWN_OPCODE);
}

static void on_frame(m17_tnc_t *t, const uint8_t *f, size_t n)
{
    t->c.frames_in++;
    uint8_t port = kiss_type_port(f[0]), cmd = kiss_type_cmd(f[0]);
    const uint8_t *p = f + 1;
    size_t pl = n - 1;
    if (f[0] == KISS_TYPE_RETURN) return;
    if (cmd == KISS_CMD_SETHARDWARE) {
        m17l_ctl_t c;
        if (port == 0 && m17l_ctl_parse(p, pl, &c)) on_control(t, &c);
        return;   /* foreign SetHardware payloads are ignored */
    }
    if (cmd == KISS_CMD_TXDELAY) { if (pl) t->txdelay = p[0]; return; }
    if (cmd == KISS_CMD_FULLDUPLEX) { if (pl) t->full_duplex = p[0] != 0; return; }
    if (cmd != KISS_CMD_DATA) return;
    if (t->state == M17_TNC_STREAM && port != M17KISS_PORT_STREAM) {
        t->c.protocol_violations++;
        stream_stop(t, true, false);
        return;
    }
    switch (port) {
    case M17KISS_PORT_PACKET_BASIC: on_basic(t, p, pl); break;
    case M17KISS_PORT_PACKET_FULL: on_full(t, p, pl); break;
    case M17KISS_PORT_STREAM: on_stream(t, p, pl); break;
#if M17L_HDRAW
    case M17L_PORT_HDRAW:
        if (t->hal.hdraw) t->hal.hdraw(t->hal.ctx, p, pl);
        else t->c.protocol_violations++;
        break;
#endif
    default: t->c.protocol_violations++;
    }
}

void m17_tnc_host_bytes(m17_tnc_t *t, const uint8_t *data, size_t len)
{
    size_t off = 0;
    while (off < len) {
        size_t used = 0;
        if (kiss_decoder_feed(&t->dec, data + off, len - off, &used) == KISS_DEC_FRAME)
            on_frame(t, t->dec.frame, t->dec.frame_len);
        off += used;
    }
    m17_tnc_poll(t);
}

void m17_tnc_poll(m17_tnc_t *t)
{
    if (t->arm_pending && t->hal.operator_confirmed && t->hal.operator_confirmed(t->hal.ctx)) {
        t->arm_pending = false;
        t->armed = tx_capable(t) && t->cfg.own_src != 0;
#if M17L_TX_WITHDRAW
        proved(t);
#endif
    }
#if M17L_TX_WITHDRAW
    packet_poll(t);
#endif
    if (t->state == M17_TNC_STREAM) {
        uint32_t now = t->hal.now_ms(t->hal.ctx);
        if ((uint32_t)(now - t->last_frame_ms) > M17_TNC_UNDERRUN_MS) {
            t->c.underruns++;
            stream_stop_as(t, true, true, M17_TNC_RESULT_UNDERRUN, M17_TNC_REFUSE_NONE);
#if M17L_ROLE_AUTO
            if (t->hal.role_hold) m17_tnc_disarm(t);     /* a held PTT grounds the wire the frames come on: see m17l_ar_env_t.starved */
#endif
        } else if ((uint32_t)(now - t->stream_start_ms) > (uint32_t)t->cfg.max_tx_seconds * 1000u + 200u) {
            t->c.max_duration_stops++;
            stream_stop_as(t, true, true, M17_TNC_RESULT_MAX_TIME, M17_TNC_REFUSE_MAX_TIME);
        }
    }
    if (t->state != M17_TNC_STREAM && !t->draining) return;
    /* CR-005: the radio's side. It may end a stream on its own (its TX checks, busy channel, TOT): stop taking frames
     * then. After the EOS frame, the stream is over only when the radio has aired (or dropped) what it queued */
    m17_tnc_radio_t r;
    radio_get(t, &r);
    if (!(r.valid & M17_TNC_RS_BUSY) || r.busy) return;
    uint8_t deny = (r.valid & M17_TNC_RS_DENY) ? r.deny : M17_TNC_REFUSE_NONE;
    if (t->state == M17_TNC_STREAM) {
        stream_stop_as(t, true, true, deny ? M17_TNC_RESULT_REFUSED : M17_TNC_RESULT_RADIO_ENDED, deny);
        return;
    }
    t->draining = false;
    if (!r.ended_well) {
        stream_result(t, deny ? M17_TNC_RESULT_REFUSED : M17_TNC_RESULT_RADIO_ENDED, deny);
        return;
    }
    t->c.tx_completed++;
    bool filled = (r.valid & M17_TNC_RS_ZERO_FILL) && r.zero_fill != t->drain_zero_fill;
    stream_result(t, filled ? M17_TNC_RESULT_SENT_ZERO_FILL : M17_TNC_RESULT_SENT, M17_TNC_REFUSE_NONE);
}

/* ---- receive path -------------------------------------------------------- */
void m17_tnc_rx_lsf(m17_tnc_t *t, const uint8_t lsf[30])
{
    if (m17kiss_lsf_is_stream(lsf))
        out_frame(t, M17KISS_PORT_STREAM, KISS_CMD_DATA, lsf, 30, NULL, 0);
}

void m17_tnc_rx_stream(m17_tnc_t *t, const uint8_t lich6[6], uint16_t fn_raw, const uint8_t payload[16])
{
    m17kiss_stream_frame_t f;
    memcpy(f.lich, lich6, 5);
    f.lich_cnt = (uint8_t)((lich6[5] >> 5) & 7);
    f.fn = fn_raw & 0x7FFF;
    f.eos = (fn_raw & 0x8000) != 0;
    memcpy(f.payload, payload, 16);
    uint8_t b[M17KISS_STREAM_FRAME_LEN];
    m17kiss_stream_frame_pack(&f, b);
    out_frame(t, M17KISS_PORT_STREAM, KISS_CMD_DATA, b, sizeof b, NULL, 0);
}

#if M17L_RX_EVENT
static void rx_packet(m17_tnc_t *t, const uint8_t lsf[30], const uint8_t *td, size_t len, const uint16_t *event)
{
    if (!len) return;
    uint16_t c = m17kiss_crc16(td, len);
    uint8_t tail[2 + M17L_EVENT_LEN] = {(uint8_t)(c >> 8), (uint8_t)c};
    size_t n = 2;
    if (event) {
        uint8_t id[7] = {lsf[28], lsf[29], tail[0], tail[1], M17L_EVENT_TAG, (uint8_t)(*event >> 8), (uint8_t)*event};
        uint16_t k = m17kiss_crc16(id, sizeof id);
        memcpy(tail + 2, id + 4, 3);
        tail[5] = (uint8_t)(k >> 8);
        tail[6] = (uint8_t)k;
        n = sizeof tail;
    }
    out_frame3(t, M17KISS_PORT_PACKET_FULL, KISS_CMD_DATA, lsf, 30, td, len, tail, n);
    if (td[0] == 0x00)
        out_frame(t, M17KISS_PORT_PACKET_BASIC, KISS_CMD_DATA, td + 1, len - 1, NULL, 0);
}

void m17_tnc_rx_packet(m17_tnc_t *t, const uint8_t lsf[30], const uint8_t *td, size_t len)
{
    rx_packet(t, lsf, td, len, NULL);
}
#else
void m17_tnc_rx_packet(m17_tnc_t *t, const uint8_t lsf[30], const uint8_t *td, size_t len)
{
    if (!len) return;
    uint16_t c = m17kiss_crc16(td, len);
    uint8_t crc[2] = {(uint8_t)(c >> 8), (uint8_t)c};
    out_frame3(t, M17KISS_PORT_PACKET_FULL, KISS_CMD_DATA, lsf, 30, td, len, crc, 2);
    if (td[0] == 0x00)
        out_frame(t, M17KISS_PORT_PACKET_BASIC, KISS_CMD_DATA, td + 1, len - 1, NULL, 0);
}
#endif

void m17_tnc_rx_lost(m17_tnc_t *t)
{
    out_frame(t, M17KISS_PORT_STREAM, KISS_CMD_DATA, NULL, 0, NULL, 0);
}

#if M17L_GW_META
bool m17_tnc_meta_wanted(const m17_tnc_t *t)
{
    return (t->cfg.capabilities & M17L_CAP_GATEWAY_META) && t->host_role == M17L_ROLE_GATEWAY;
}

void m17_tnc_rx_meta(m17_tnc_t *t, uint8_t kind, uint8_t ref, int8_t rssi, uint8_t quality, uint8_t can, uint8_t flags)
{
    if (!m17_tnc_meta_wanted(t)) return;
    uint8_t hdr[M17L_CTL_HDR], args[6] = {kind, ref, (uint8_t)rssi, quality, (uint8_t)(can & 0x0F), flags};
    m17l_ctl_build(M17L_OP_RX_META, t->meta_seq++, NULL, 0, hdr, sizeof hdr);
    out_frame(t, 0, KISS_CMD_SETHARDWARE, hdr, sizeof hdr, args, sizeof args);
}

#if M17L_RX_EVENT
bool m17_tnc_event_wanted(const m17_tnc_t *t)
{
    return (t->cfg.capabilities & M17L_CAP_RX_EVENT) && t->rx_event;
}

void m17_tnc_rx_packet_ev(m17_tnc_t *t, const uint8_t lsf[30], const uint8_t *td, size_t len, uint16_t event)
{
    rx_packet(t, lsf, td, len, m17_tnc_event_wanted(t) ? &event : NULL);
}

void m17_tnc_rx_meta_ev(m17_tnc_t *t, uint8_t ref, int8_t rssi, uint8_t can, uint8_t flags, const m17_tnc_event_t *e)
{
    if (!m17_tnc_event_wanted(t)) return;
    uint8_t hdr[M17L_CTL_HDR];
    uint8_t a[6 + M17L_META_EXT_LEN] = {
        M17L_META_PACKET, ref, (uint8_t)rssi, M17L_META_QUALITY_UNKNOWN, (uint8_t)(can & 0x0F),
        (uint8_t)(flags | M17L_META_EXT_ID), M17L_META_EXT_VERSION, (uint8_t)(e->event >> 8), (uint8_t)e->event,
        (uint8_t)(e->pkt_crc >> 8), (uint8_t)e->pkt_crc, (uint8_t)(e->lsf_crc >> 8), (uint8_t)e->lsf_crc, e->basis,
        (uint8_t)(e->age_ms >> 8), (uint8_t)e->age_ms };
    uint16_t c = m17kiss_crc16(a, sizeof a - 2);      /* a KISS control frame has no check of its own */
    a[sizeof a - 2] = (uint8_t)(c >> 8);
    a[sizeof a - 1] = (uint8_t)c;
    m17l_ctl_build(M17L_OP_RX_META, t->meta_seq++, NULL, 0, hdr, sizeof hdr);
    out_frame(t, 0, KISS_CMD_SETHARDWARE, hdr, sizeof hdr, a, sizeof a);
}
#endif
#endif
