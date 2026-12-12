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

static void stream_stop(m17_tnc_t *t, bool aborted, bool notify_host)
{
    if (t->state != M17_TNC_STREAM) return;
    t->state = M17_TNC_IDLE;
    if (aborted) t->c.tx_aborted++;
    if (t->hal.tx_stream_end) t->hal.tx_stream_end(t->hal.ctx, aborted);
    if (notify_host) out_frame(t, M17KISS_PORT_STREAM, KISS_CMD_DATA, NULL, 0, NULL, 0);
}

void m17_tnc_set_station(m17_tnc_t *t, uint64_t own_src, uint8_t can)
{
    if (own_src != t->cfg.own_src) m17_tnc_disarm(t);
    t->cfg.own_src = own_src;
    t->cfg.can = (uint8_t)(can & 0x0F);
}

void m17_tnc_disarm(m17_tnc_t *t)
{
    t->armed = false;
    t->arm_pending = false;
    stream_stop(t, true, false);
}

/* every TX passes here */
static bool tx_allowed(m17_tnc_t *t, uint32_t cap, uint32_t duration_ms, const uint8_t *lsf)
{
    if (!t->armed || !(t->cfg.capabilities & cap) || t->cfg.own_src == 0) {
        t->c.tx_refused++;
        return false;
    }
    if (lsf && lsf_src(lsf) != t->cfg.own_src) {   /* no transmissions under another callsign */
        t->c.src_mismatch++;
        t->c.tx_refused++;
        return false;
    }
    if (duration_ms > (uint32_t)t->cfg.max_tx_seconds * 1000u) {
        t->c.max_duration_stops++;
        t->c.tx_refused++;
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
    if (!tx_allowed(t, M17L_CAP_TX_PACKET, packet_ms(nhead + len), lsf)) return;
    if (t->hal.tx_packet && t->hal.tx_packet(t->hal.ctx, lsf, head, nhead, data, len)) t->c.tx_bursts++;
    else t->c.tx_refused++;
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
        if (!tx_allowed(t, M17L_CAP_TX_STREAM, 0, p)) return;
        if (!t->hal.tx_stream_begin || !t->hal.tx_stream_begin(t->hal.ctx, p)) { t->c.tx_refused++; return; }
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
    if ((t->stream_frames + 2u) * M17_TNC_FRAME_MS > (uint32_t)t->cfg.max_tx_seconds * 1000u) {
        t->c.max_duration_stops++;
        stream_stop(t, true, true);
        return;
    }
    if (!t->hal.tx_stream_frame(t->hal.ctx, f.fn, f.eos, f.payload)) {
        t->c.dropped_host_frames++;          /* modem queue full: host sends too fast */
        return;
    }
    t->stream_frames++;
    if (f.eos) stream_stop(t, false, false);
}

static void on_control(m17_tnc_t *t, const m17l_ctl_t *r)
{
    if (r->opcode & M17L_CTL_RESPONSE) return;
    if (r->version != M17L_CTL_VERSION) { ctl_error(t, r, M17L_ERR_VERSION); return; }
    uint8_t a[64];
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
        ctl_reply(t, r, a, k);
        return;
    }
    case M17L_OP_GET_STATUS: {
        a[0] = t->armed; a[1] = t->arm_pending; a[2] = t->state == M17_TNC_STREAM;
        uint32_t v[6] = {t->c.tx_bursts, t->c.tx_refused, t->c.underruns, t->c.dropped_host_frames,
                         t->c.dropped_rx_frames, t->c.protocol_violations};
        for (int i = 0; i < 6; i++) put_u32(a + 3 + 4 * i, v[i]);
        ctl_reply(t, r, a, 27);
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
        stream_stop(t, true, false);
        ctl_reply(t, r, NULL, 0);
        return;
    default:
        ctl_error(t, r, M17L_ERR_UNKNOWN_OPCODE);
    }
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
    }
    if (t->state == M17_TNC_STREAM) {
        uint32_t now = t->hal.now_ms(t->hal.ctx);
        if ((uint32_t)(now - t->last_frame_ms) > M17_TNC_UNDERRUN_MS) {
            t->c.underruns++;
            stream_stop(t, true, true);
        } else if ((uint32_t)(now - t->stream_start_ms) > (uint32_t)t->cfg.max_tx_seconds * 1000u + 200u) {
            t->c.max_duration_stops++;
            stream_stop(t, true, true);
        }
    }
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

void m17_tnc_rx_packet(m17_tnc_t *t, const uint8_t lsf[30], const uint8_t *td, size_t len)
{
    if (!len) return;
    uint16_t c = m17kiss_crc16(td, len);
    uint8_t crc[2] = {(uint8_t)(c >> 8), (uint8_t)c};
    out_frame3(t, M17KISS_PORT_PACKET_FULL, KISS_CMD_DATA, lsf, 30, td, len, crc, 2);
    if (td[0] == 0x00)
        out_frame(t, M17KISS_PORT_PACKET_BASIC, KISS_CMD_DATA, td + 1, len - 1, NULL, 0);
}

void m17_tnc_rx_lost(m17_tnc_t *t)
{
    out_frame(t, M17KISS_PORT_STREAM, KISS_CMD_DATA, NULL, 0, NULL, 0);
}
