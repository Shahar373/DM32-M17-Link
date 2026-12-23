/* SPDX-License-Identifier: MIT */
/* FP3 review: the real m17link_port.c / m17_tnc.c / m17link_role.c / kiss.c behind a recording radio. HOST only. */
#include "m17link_port.h"
#include "m17link_role.h"

#include <string.h>

static m17l_port_t P;
static m17l_role_t RO;
static uint32_t T, GEN;
static uint64_t OWN;
static int submits, begins, frames, ends, aborts, refuse;
static uint8_t rec[M17L_GWREC_LEN];

static uint32_t now_ms(void *c) { (void)c; return T; }
static bool submit(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{ (void)c; (void)dst; (void)type; (void)d; (void)n; if (refuse) return false; submits++; return true; }
static void station(void *c, uint64_t *o, uint8_t *can, uint32_t *g) { (void)c; *o = OWN; *can = 0; *g = GEN; }
static bool sb(void *c, uint64_t d, uint8_t t) { (void)c; (void)d; (void)t; begins++; return true; }
static bool sf(void *c, const uint8_t p[16], bool e) { (void)c; (void)p; (void)e; frames++; return true; }
static void se(void *c, bool a) { (void)c; ends++; aborts += a; }
static void rs(void *c, m17_tnc_radio_t *o) { (void)c; memset(o, 0, sizeof *o); o->valid = M17_TNC_RS_CHANNEL | M17_TNC_RS_INHIBIT; }
static int8_t rssi(void *c) { (void)c; return -90; }
static size_t dev(void *c, const uint8_t **o)
{ (void)c; m17l_gwstat_t s; m17l_role_status(&RO, &P, NULL, T, &s); *o = rec; return m17l_gwstat_encode(&s, rec, sizeof rec); }

static int withdrawn;
#if defined(M17L_TX_WITHDRAW) && M17L_TX_WITHDRAW
static bool wd(void *c) { (void)c; bool any = submits > withdrawn; withdrawn = submits; return any; }
#endif

void fx_init(uint64_t own, uint32_t t)
{
    static const m17l_ops_t ops = {.now_ms = now_ms, .submit_packet = submit, .stream_begin = sb, .stream_frame = sf,
        .stream_end = se, .station = station, .radio_status = rs, .rx_rssi = rssi, .device_status = dev,
#if defined(M17L_TX_WITHDRAW) && M17L_TX_WITHDRAW
        .withdraw = wd,
#endif
    };
    m17_tnc_config_t cfg = {0, 0, M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_PACKET | M17L_CAP_TX_STREAM, 10, "fw", "p"};
    submits = begins = frames = ends = aborts = refuse = withdrawn = 0;
    OWN = own; T = t; GEN = 1;
    m17l_port_init(&P, &ops, &cfg);
    m17l_role_init(&RO);
}
void fx_time(uint32_t t) { T = t; }
void fx_ctx(uint64_t own, uint32_t gen) { OWN = own; GEN = gen; }
void fx_poll(void) { m17l_port_poll(&P); }
void fx_feed(const uint8_t *b, size_t n) { m17l_port_feed(&P, b, n); }
size_t fx_out(uint8_t *b, size_t n) { return m17l_port_output(&P, b, n); }
void fx_confirm(int y) { m17l_port_confirm(&P, y != 0); }
void fx_disarm(void) { m17l_port_disarm(&P); }
void fx_abort(void) { m17l_port_abort(&P); }
int fx_role(int r) { return m17l_role_set(&RO, &P, (uint8_t)r); }
void fx_rx_packet(const uint8_t *lsf, const uint8_t *d, size_t n) { m17l_port_rx_packet(&P, lsf, d, n); }
/* 0 armed 1 pending 2 session 3 host role 4 submits 5 stream begins 6 frames 7 ends 8 aborts 9 ring drops 10 tnc refused */
uint32_t fx_get(int k)
{
    const uint32_t v[] = {m17l_port_armed(&P), m17l_port_confirm_pending(&P), m17l_port_session(&P), m17l_port_host_role(&P),
        (uint32_t)submits, (uint32_t)begins, (uint32_t)frames, (uint32_t)ends, (uint32_t)aborts, P.c.ring_drops, P.tnc.c.tx_refused};
    return v[k];
}
/* what the radio side was told after a packet was handed over: stream_end, and withdraw where the port has it */
int fx_radio_calls_after_submit(void) { return ends + withdrawn; }
