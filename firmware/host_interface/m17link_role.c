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
    o->ack_owner = (o->session && o->host_role == M17L_ROLE_GATEWAY) ? M17L_OWNER_HOST : M17L_OWNER_RADIO;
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

#endif
