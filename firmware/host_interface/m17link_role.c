/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
#include "m17link_role.h"

#include <string.h>

#if M17L_ROLE

void m17l_role_init(m17l_role_t *r)
{
    memset(r, 0, sizeof *r);
    r->role = M17L_DEVROLE_HANDHELD;
}

bool m17l_role_set(m17l_role_t *r, m17l_port_t *port, uint8_t role)
{
    if (role >= M17L_DEVROLE_COUNT) return false;
    if (role == r->role) return true;
    if (port != NULL) {
        bool had_rights = m17l_port_armed(port) || m17l_port_confirm_pending(port);
        bool streaming = port->tnc.state == M17_TNC_STREAM;
        if (streaming) {
            m17l_port_abort(port);
            r->streams_aborted++;
        }
        m17l_port_disarm(port);       /* TX rights, a pending question and the operator's yes all end here */
        if (had_rights || streaming) r->rights_dropped++;
    }
    r->role = role;
    r->switches++;
    return true;
}

const char *m17l_role_name(uint8_t role)
{
    switch (role) {
    case M17L_DEVROLE_HANDHELD: return "HANDHELD";
    case M17L_DEVROLE_GATEWAY: return "GATEWAY";
    case M17L_DEVROLE_PC: return "PC / TERMINAL";
    default: return "UNKNOWN";
    }
}

void m17l_role_status(const m17l_role_t *r, const m17l_port_t *port, const m17l_role_radio_t *radio,
                      uint32_t now_ms, m17l_gwstat_t *o)
{
    memset(o, 0, sizeof *o);
    o->role = r->role;
    o->role_switches = r->switches;
    o->rights_dropped = r->rights_dropped;
    if (port == NULL) return;                        /* no host port in this build: everything stays UNKNOWN */

    o->valid |= M17L_GWS_V_SESSION | M17L_GWS_V_COUNTERS;
    o->session = m17l_port_session(port);
    o->caps = m17l_port_caps(port);
#if M17L_RX_HOLD
    o->held = m17l_port_held(port);
#endif
#if M17L_GW_META
    o->host_role = m17l_port_host_role(port);
    o->valid |= M17L_GWS_V_HOSTROLE;
#endif
    if (radio != NULL && (radio->valid & M17_TNC_RS_INHIBIT)) {
        o->valid |= M17L_GWS_V_INHIBIT;
        o->tx_inhibit = radio->tx_inhibit;
    }
    if (radio != NULL && (radio->valid & M17_TNC_RS_CHANNEL)) {
        o->valid |= M17L_GWS_V_CHANNEL;
        o->channel_busy = radio->channel_busy;
        o->rx_active = radio->rx_active;
    }
    /* authorization: what the radio would do with a host TX request now. It is never inferred from the role */
    if (!o->session) o->auth = M17L_AUTH_NO_SESSION;
    else if (o->valid & M17L_GWS_V_INHIBIT && o->tx_inhibit) o->auth = M17L_AUTH_INHIBITED;
    else if (m17l_port_armed(port)) o->auth = M17L_AUTH_ARMED;
    else if (m17l_port_confirm_pending(port)) o->auth = M17L_AUTH_ASKED;
    else o->auth = M17L_AUTH_NONE;

#if M17L_GW_META
    /* ownership and link: one rule for the receipts (the host's declaration while its session lives), and the screen's
     * reading of it. A session that ends returns the receipts to the radio on the same poll (m17l_port_poll) */
    o->valid |= M17L_GWS_V_OWNER;
#if M17L_TX_WITHDRAW
    o->ack_owner = m17l_port_host_acks(port) ? M17L_OWNER_HOST : M17L_OWNER_RADIO;
#else
    o->ack_owner = (o->session && o->host_role == M17L_ROLE_GATEWAY) ? M17L_OWNER_HOST : M17L_OWNER_RADIO;
#endif
    o->host_role_lost = port->c.host_role_lost;
    if (!o->session) o->link = M17L_LINK_DISCONNECTED;
    else {
        bool declared = o->host_role == M17L_ROLE_GATEWAY, is_gw = r->role == M17L_DEVROLE_GATEWAY;
        if (declared != is_gw) o->link_why |= M17L_LINKWHY_MISMATCH;
        if ((o->valid & M17L_GWS_V_INHIBIT) && o->tx_inhibit) o->link_why |= M17L_LINKWHY_INHIBIT;
        if (is_gw && !(o->valid & M17L_GWS_V_CHANNEL)) o->link_why |= M17L_LINKWHY_NO_CHANNEL;
        o->link = o->link_why ? M17L_LINK_DEGRADED : o->held ? M17L_LINK_HELD : M17L_LINK_CONNECTED;
    }
#endif

    if (port->tnc.packet_any) {                  /* the latest packet the host sent, with the message it carried */
        o->valid |= M17L_GWS_V_HOSTTX;
        o->host_pkt_id = port->tnc.packet_id;
        o->host_pkt_result = port->tnc.packet_result;
        o->host_pkt_refusal = port->tnc.packet_refusal;
        o->host_pkt_vd_type = port->tnc.packet_vd_type;
        o->host_pkt_vd_id = port->tnc.packet_vd_id;
    }
    {
        uint64_t asrc; uint16_t aid; uint8_t ares; uint32_t aat;
        if (m17l_port_last_rx_ack(port, &asrc, &aid, &ares, &aat)) {
            o->valid |= M17L_GWS_V_RXACK;
            o->rxack_src = asrc;
            o->rxack_id = aid;
            o->rxack_result = ares;
            o->rxack_age_ms = (uint32_t)(now_ms - aat);
        }
    }
    uint64_t src;
    uint32_t at;
    if (m17l_port_last_rx(port, &src, &at)) {
        o->valid |= M17L_GWS_V_LAST_RX;
        o->last_rx_src = src;
        o->last_rx_age_ms = (uint32_t)(now_ms - at);
    }
    const m17l_port_counters_t *c = &port->c;
    o->rx_lsf = c->rx_lsf;
    o->rx_packets = c->rx_packets;
    o->rx_stream_frames = c->rx_stream;
    o->tx_packets = c->tx_submitted;
    o->tx_streams = c->tx_streams;
    o->err_ring_drops = c->ring_drops;
    o->err_untrusted = c->untrusted_drops;
    o->err_tx_rejected = c->tx_rejected_lsf;
    o->err_tx_refused = c->tx_refused_radio + port->tnc.c.tx_refused;
    o->err_stream_aborts = c->tx_stream_aborts;
    o->err_protocol = port->tnc.c.protocol_violations;
}

/* ---- the record on the wire ---- */
static void p16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static void p32(uint8_t *p, uint32_t v) { p16(p, (uint16_t)(v >> 16)); p16(p + 2, (uint16_t)v); }
static uint16_t g16(const uint8_t *p) { return (uint16_t)((p[0] << 8) | p[1]); }
static uint32_t g32(const uint8_t *p) { return ((uint32_t)g16(p) << 16) | g16(p + 2); }

enum { F_SESSION = 1, F_HELD = 2, F_BUSY = 4, F_RX = 8, F_INHIBIT = 16 };

size_t m17l_gwstat_encode(const m17l_gwstat_t *s, uint8_t *o, size_t cap)
{
    if (cap < M17L_GWREC_LEN) return 0;
    memset(o, 0, M17L_GWREC_LEN);
    o[0] = M17L_GWREC_VERSION;
    p16(o + 1, s->valid);
    o[3] = s->role;
    o[4] = s->auth;
    o[5] = (uint8_t)((s->session ? F_SESSION : 0) | (s->held ? F_HELD : 0) | (s->channel_busy ? F_BUSY : 0) |
                     (s->rx_active ? F_RX : 0) | (s->tx_inhibit ? F_INHIBIT : 0));
    o[6] = s->host_role;
    p32(o + 7, s->caps);
    for (unsigned i = 0; i < 6; i++) o[11 + i] = (uint8_t)(s->last_rx_src >> (40 - 8 * i));
    p32(o + 17, (s->valid & M17L_GWS_V_LAST_RX) ? s->last_rx_age_ms : M17L_GWREC_AGE_UNKNOWN);
    const uint32_t v[11] = { s->rx_lsf, s->rx_packets, s->rx_stream_frames, s->tx_packets, s->tx_streams,
                             s->err_ring_drops, s->err_untrusted, s->err_tx_rejected, s->err_tx_refused,
                             s->err_stream_aborts, s->err_protocol };
    for (unsigned i = 0; i < 11; i++) p32(o + 21 + 4 * i, v[i]);
    p16(o + 65, (uint16_t)(s->role_switches > 0xFFFFu ? 0xFFFFu : s->role_switches));
    p16(o + 67, (uint16_t)(s->rights_dropped > 0xFFFFu ? 0xFFFFu : s->rights_dropped));
    /* ownership block (valid bit OWNER): who acknowledges addressed messages, the link, why it is degraded */
    o[69] = s->ack_owner;
    o[70] = s->link;
    o[71] = s->link_why;
    p16(o + 72, (uint16_t)(s->host_role_lost > 0xFFFFu ? 0xFFFFu : s->host_role_lost));
    /* identity block: valid bits HOSTTX and RXACK */
    o[74] = s->host_pkt_id;
    o[75] = s->host_pkt_result;
    o[76] = s->host_pkt_refusal;
    o[77] = s->host_pkt_vd_type;
    p16(o + 78, s->host_pkt_vd_id);
    o[80] = (s->valid & M17L_GWS_V_RXACK) ? s->rxack_result : 0xFFu;
    p16(o + 81, s->rxack_id);
    for (unsigned i = 0; i < 6; i++) o[83 + i] = (uint8_t)(s->rxack_src >> (40 - 8 * i));
    p32(o + 89, (s->valid & M17L_GWS_V_RXACK) ? s->rxack_age_ms : M17L_GWREC_AGE_UNKNOWN);
    return M17L_GWREC_LEN;
}

bool m17l_gwstat_decode(const uint8_t *in, size_t len, m17l_gwstat_t *s)
{
    memset(s, 0, sizeof *s);
    if (len < M17L_GWREC_CORE || in[0] != M17L_GWREC_VERSION) return false;   /* a longer record of version 1 is read as 1 */
    s->valid = g16(in + 1);
    s->role = in[3];
    s->auth = in[4];
    s->session = (in[5] & F_SESSION) != 0;
    s->held = (in[5] & F_HELD) != 0;
    s->channel_busy = (in[5] & F_BUSY) != 0;
    s->rx_active = (in[5] & F_RX) != 0;
    s->tx_inhibit = (in[5] & F_INHIBIT) != 0;
    s->host_role = in[6];
    s->caps = g32(in + 7);
    for (unsigned i = 0; i < 6; i++) s->last_rx_src = (s->last_rx_src << 8) | in[11 + i];
    s->last_rx_age_ms = g32(in + 17);
    uint32_t *v[11] = { &s->rx_lsf, &s->rx_packets, &s->rx_stream_frames, &s->tx_packets, &s->tx_streams,
                        &s->err_ring_drops, &s->err_untrusted, &s->err_tx_rejected, &s->err_tx_refused,
                        &s->err_stream_aborts, &s->err_protocol };
    for (unsigned i = 0; i < 11; i++) *v[i] = g32(in + 21 + 4 * i);
    s->role_switches = g16(in + 65);
    s->rights_dropped = g16(in + 67);
    if (len >= M17L_GWREC_OWNER) {                   /* a shorter record (an older radio) has no ownership block */
        s->ack_owner = in[69];
        s->link = in[70];
        s->link_why = in[71];
        s->host_role_lost = g16(in + 72);
    } else {
        s->valid &= (uint16_t)~M17L_GWS_V_OWNER;     /* UNKNOWN, never a default shown as a value */
    }
    if (len >= M17L_GWREC_LEN) {                     /* the identity block */
        s->host_pkt_id = in[74];
        s->host_pkt_result = in[75];
        s->host_pkt_refusal = in[76];
        s->host_pkt_vd_type = in[77];
        s->host_pkt_vd_id = g16(in + 78);
        s->rxack_result = in[80];
        s->rxack_id = g16(in + 81);
        s->rxack_src = 0;
        for (unsigned i = 0; i < 6; i++) s->rxack_src = (s->rxack_src << 8) | in[83 + i];
        s->rxack_age_ms = g32(in + 89);
    } else {
        s->valid &= (uint16_t)~(M17L_GWS_V_HOSTTX | M17L_GWS_V_RXACK);
    }
    return true;
}

#endif
