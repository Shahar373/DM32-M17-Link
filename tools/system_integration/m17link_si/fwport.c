/* SPDX-License-Identifier: MIT */
/* Host build of the REAL firmware KISS host port (firmware/host_interface/m17link_port.c + m17_tnc.c): the DM32 side of the
 * Gateway's serial cable. Below it is a scripted radio (air packets in/out, channel report, operator confirmation): that part
 * is this file's stand-in (SIMULATION). The KISS framing, capability report, arming, host session, packet submit, RX forwarding
 * and the gateway role are the firmware's. Nothing here transmits. */
#include "m17link_port.h"
#if M17L_ROLE
#include "m17link_role.h"
#endif
#include <stdlib.h>
#include <string.h>

#define QN 64
typedef struct { uint64_t dst; uint8_t type; uint8_t data[900]; size_t len; } txp_t;

typedef struct {
    m17l_port_t p;
    uint32_t now;
    uint64_t own;
    uint8_t can;
    uint32_t gen;
    int refuse;          /* the radio refuses submits (TX inhibit / busy) */
    int chan_mode;       /* 0 channel not reported (unknown), 1 reported clear, 2 reported busy */
    int auto_confirm;    /* the operator answers "Host TX?" on the keypad (a human act: tests set it explicitly) */
    txp_t q[QN];
    unsigned qh, qt;
    unsigned submits;
#if M17L_ROLE
    m17l_role_t role;
#endif
} fp_t;

static uint16_t crc16_m17(const uint8_t *d, size_t n)
{
    uint16_t c = 0xFFFF;
    for (size_t i = 0; i < n; i++) { c ^= (uint16_t)d[i] << 8; for (int k = 0; k < 8; k++) c = (c & 0x8000) ? (uint16_t)((c << 1) ^ 0x5935) : (uint16_t)(c << 1); }
    return c;
}
static uint32_t f_now(void *c) { return ((fp_t *)c)->now; }
static bool f_submit(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    fp_t *f = c;
    if (f->refuse || f->qt - f->qh >= QN) return false;
    txp_t *t = &f->q[f->qt++ % QN];
    t->dst = dst; t->type = type; t->len = n > sizeof t->data ? sizeof t->data : n; memcpy(t->data, d, t->len);
    f->submits++;
    return true;
}
static void f_station(void *c, uint64_t *own, uint8_t *can, uint32_t *gen)
{ fp_t *f = c; *own = f->own; *can = f->can; *gen = f->gen; }
static void f_status(void *c, m17_tnc_radio_t *o)
{
    fp_t *f = c;
    memset(o, 0, sizeof *o);
    o->valid = M17_TNC_RS_INHIBIT;
    o->inhibit = f->refuse != 0;
    if (f->chan_mode) { o->valid |= M17_TNC_RS_CHANNEL; o->channel_busy = f->chan_mode == 2; }
}

#if M17L_ROLE
/* the binding's GET_DEVICE hook (firmware/rf_tree/core/m17link/m17link_rf.c device_status), with this file's radio as the source */
static size_t f_device_status(void *c, const uint8_t **out)
{
    static uint8_t rec[M17L_GWREC_LEN];
    fp_t *f = c;
    m17_tnc_radio_t rs;
    m17l_role_radio_t rr;
    m17l_gwstat_t s;
    memset(&rs, 0, sizeof rs); f_status(f, &rs);
    memset(&rr, 0, sizeof rr);
    rr.valid = rs.valid; rr.channel_busy = rs.channel_busy; rr.rx_active = rs.rx_active; rr.tx_inhibit = rs.inhibit;
    m17l_role_status(&f->role, &f->p, &rr, f->now, &s);
    *out = rec;
    return m17l_gwstat_encode(&s, rec, sizeof rec);
}
#endif
#if M17L_GW_META
static int8_t f_rssi(void *c) { (void)c; return -90; }
#endif
fp_t *fp_new(uint64_t own, uint8_t can, uint32_t caps, int chan_mode, int gw_meta)
{
    fp_t *f = calloc(1, sizeof *f);
    f->own = own; f->can = can; f->gen = 1; f->chan_mode = chan_mode; f->now = 1000;
    m17l_ops_t ops = {0};
    ops.now_ms = f_now; ops.submit_packet = f_submit; ops.station = f_station; ops.ctx = f;
    if (chan_mode >= 0 && gw_meta) ops.radio_status = f_status;
#if M17L_GW_META
    if (gw_meta) ops.rx_rssi = f_rssi;      /* with radio_status: the TNC claims GATEWAY_META (a host may declare the gateway role) */
#endif
    m17_tnc_config_t cfg = {own, can, caps, 10, "host-build", "preview-reliable"};
#if M17L_ROLE
    m17l_role_init(&f->role);
    ops.device_status = f_device_status;
#endif
    m17l_port_init(&f->p, &ops, &cfg);
    return f;
}
void fp_free(fp_t *f) { free(f); }
void fp_set_now(fp_t *f, uint32_t n) { f->now = n; }
void fp_set_refuse(fp_t *f, int v) { f->refuse = v; }
void fp_set_chan(fp_t *f, int m) { f->chan_mode = m; }
void fp_bump_generation(fp_t *f) { f->gen++; }
void fp_feed(fp_t *f, const uint8_t *b, size_t n) { m17l_port_feed(&f->p, b, n); }
size_t fp_read(fp_t *f, uint8_t *b, size_t max) { return m17l_port_output(&f->p, b, max); }
void fp_poll(fp_t *f)
{
    m17l_port_poll(&f->p);
    if (m17l_port_confirm_pending(&f->p) && f->auto_confirm) m17l_port_confirm(&f->p, true);
}
void fp_set_auto_confirm(fp_t *f, int v) { f->auto_confirm = v; }
int fp_confirm_pending(fp_t *f) { return m17l_port_confirm_pending(&f->p); }
void fp_confirm(fp_t *f, int allow) { m17l_port_confirm(&f->p, allow != 0); }
void fp_disarm(fp_t *f) { m17l_port_disarm(&f->p); }
int fp_armed(fp_t *f) { return m17l_port_armed(&f->p); }
int fp_session(fp_t *f) { return m17l_port_session(&f->p); }
int fp_host_role(fp_t *f)
{
#if M17L_GW_META
    return m17l_port_host_role(&f->p);
#else
    (void)f; return -1;
#endif
}
uint32_t fp_caps(fp_t *f) { return f->p.tnc.cfg.capabilities; }
/* the radio's air: pop a packet it was asked to transmit */
int fp_pop_air(fp_t *f, uint64_t *dst, uint8_t *type, uint8_t *data, size_t cap)
{
    if (f->qh == f->qt) return -1;
    txp_t *t = &f->q[f->qh++ % QN];
    *dst = t->dst; *type = t->type;
    size_t n = t->len > cap ? cap : t->len;
    memcpy(data, t->data, n);
    return (int)n;
}
/* the radio decoded a packet from the air: forward it (only while the host session is open, as the firmware does) */
void fp_air_packet(fp_t *f, uint64_t src, uint64_t dst, const uint8_t *type_and_data, size_t len)
{
    uint8_t lsf[30] = {0};
    for (int i = 0; i < 6; i++) { lsf[i] = (uint8_t)(dst >> (40 - 8 * i)); lsf[6 + i] = (uint8_t)(src >> (40 - 8 * i)); }
    /* TYPE: packet mode (bit 0), CAN */
    lsf[12] = (uint8_t)((((f->can & 0xF) << 7) | 0x0001) >> 8); lsf[13] = (uint8_t)(((f->can & 0xF) << 7) | 0x0001);
    uint16_t crc = crc16_m17(lsf, 28);
    lsf[28] = (uint8_t)(crc >> 8); lsf[29] = (uint8_t)crc;
    m17l_port_rx_lsf(&f->p, lsf);
    m17l_port_rx_packet(&f->p, lsf, type_and_data, len);
}
uint32_t fp_counter(fp_t *f, int which)
{
    switch (which) {
    case 0: return f->p.c.rx_packets; case 1: return f->p.c.tx_submitted; case 2: return f->p.c.no_session_drops;
    case 3: return f->p.c.ring_drops; case 4: return f->p.c.tx_refused_radio; case 5: return f->p.tnc.c.protocol_violations;
    default: return 0;
    }
}

#if M17L_ROLE
/* the operator picks a role on the radio's keys (REAL m17l_role_set: drops host TX rights, a question and a stream; arms nothing) */
int fp_set_role(fp_t *f, int role) { return m17l_role_set(&f->role, &f->p, (uint8_t)role); }
int fp_role(fp_t *f) { return f->role.role; }
uint32_t fp_role_counter(fp_t *f, int which) { return which ? f->role.rights_dropped : f->role.switches; }
void fp_hear(fp_t *f, uint64_t src, uint64_t dst)
{
    uint8_t d[1] = {0};
    fp_air_packet(f, src, dst, d, 1);
}
#endif
