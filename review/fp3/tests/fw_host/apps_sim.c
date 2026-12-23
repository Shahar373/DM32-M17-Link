/* SPDX-License-Identifier: MIT */
/* FP3 review: up to four copies of the real apps service (messenger, reliable retries, position reports) on a
 * simulated half-duplex channel. Python sets loss, blocks and restarts. HOST / SIMULATION only. */
#include "m17l_apps.h"
#include "m17l_rtx.h"

#include <stdlib.h>
#include <string.h>

#define N 4
#define LOGN 20000
typedef struct {
    m17l_apps_t a;
    uint64_t own;
    uint32_t boot, cx, tok, next_tok, done_at, seedv;
    bool used, able, busy, host_gw, up;
    uint64_t dst; uint8_t type, buf[256]; size_t n;
    m17l_rsrc_pos_t pos; m17l_rsrc_dev_t dev;
    uint32_t last_tok; bool have_res, res; unsigned notifies;
} radio_t;
static radio_t R[N];
static uint32_t T, rs = 1;
static int loss[N][N], drop_ack_from;
typedef struct { uint32_t t; int from; uint64_t dst; uint8_t type; uint16_t n; uint8_t d[200]; } log_t;
static log_t L[LOGN]; static int nl;

static uint32_t rnd(uint32_t n) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return rs % n; }
static uint32_t f_now(void *c) { return T - ((radio_t *)c)->boot; }
static uint64_t f_own(void *c) { return ((radio_t *)c)->own; }
static uint32_t f_cx(void *c) { return ((radio_t *)c)->cx; }
static uint16_t f_seed(void *c) { return (uint16_t)((radio_t *)c)->seedv; }
static bool f_hgw(void *c) { return ((radio_t *)c)->host_gw; }
static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    radio_t *r = c;
    if (r->tok || !r->able || n > sizeof r->buf) return 0;
    memcpy(r->buf, d, n); r->n = n; r->dst = dst; r->type = type;
    r->tok = ++r->next_tok; r->done_at = T + 200 + rnd(400);
    return r->tok;
}
static bool f_res(void *c, uint32_t *t, bool *s)
{ radio_t *r = c; if (!r->have_res) return false; r->have_res = false; *t = r->last_tok; *s = r->res; return true; }
static bool f_loc(void *c, m17l_vd_location_t *o)
{ radio_t *r = c; if (!r->pos.have) return false; o->lat_e7 = r->pos.lat_e7; o->lon_e7 = r->pos.lon_e7; o->alt_m = 0; o->flags = 0; return true; }
static bool f_fix(void *c, m17l_posrep_fix_t *o)
{ radio_t *r = c; if (!r->pos.have) return false; memset(o, 0, sizeof *o); o->valid = true; o->from_receiver = r->pos.receiver;
  o->fix_ms = r->pos.fix_ms; o->lat_e7 = r->pos.lat_e7; o->lon_e7 = r->pos.lon_e7; o->acc_m = M17L_POSREP_ACC_UNKNOWN; return true; }
static bool f_ok(void *c) { radio_t *r = c; return r->able && !r->busy && !r->tok; }
static bool f_able(void *c) { return ((radio_t *)c)->able; }
static void f_in(void *c, m17l_rsrc_pos_t *p, m17l_rsrc_dev_t *d, bool *fr) { radio_t *r = c; *p = r->pos; *d = r->dev; *fr = f_ok(c); }
static void f_note(void *c, const m17l_msg_t *m) { (void)m; ((radio_t *)c)->notifies++; }

void sx_reset(uint32_t t0, uint32_t seed) { memset(R, 0, sizeof R); memset(loss, 0, sizeof loss); T = t0; rs = seed | 1; nl = 0; drop_ack_from = -1; }
void sx_boot(int i, uint64_t own, uint32_t seed)       /* a power-up: RAM starts empty, the clock at 0 */
{
    radio_t *r = &R[i];
    uint32_t nt = r->next_tok; m17l_rsrc_pos_t pos = r->pos; m17l_rsrc_dev_t dev = r->dev;
    memset(r, 0, sizeof *r); r->pos = pos; r->dev = dev; r->next_tok = nt;
    r->own = own; r->boot = T; r->cx = 1; r->used = r->able = r->up = true; r->seedv = seed;
    m17l_apps_ops_t o = {.send_packet = f_send, .packet_result = f_res, .own = f_own, .now_ms = f_now, .location = f_loc,
        .notify = f_note, .context = f_cx, .seed = f_seed, .posrep_fix = f_fix, .posrep_tx_ok = f_ok, .host_gateway = f_hgw,
        .rc23_inputs = f_in, .rc23_tx_able = f_able, .ctx = r};
    m17l_apps_init(&r->a, &o);
}
void sx_clock(int i, uint32_t ms) { R[i].boot = T - ms; }      /* this radio has been up for ms */
void sx_loss(int from, int to, int pct) { loss[from][to] = pct; }
void sx_drop_acks(int from) { drop_ack_from = from; }
void sx_able(int i, int v) { R[i].able = v; }
void sx_busy(int i, int v) { R[i].busy = v; }
void sx_ctx(int i, uint32_t v) { R[i].cx = v; }
void sx_host(int i, int v) { R[i].host_gw = v; }
void sx_set(int i, int receipts, int ask) { R[i].a.msgr.set.receipts = receipts; R[i].a.msgr.set.ask_receipt = ask; }
void sx_fix(int i, int have, int receiver, int32_t lat, int32_t lon, uint32_t age)
{ m17l_rsrc_pos_t *p = &R[i].pos; memset(p, 0, sizeof *p); p->have = have; p->receiver = receiver; p->gps_on = true; p->lat_e7 = lat; p->lon_e7 = lon;
  p->alt_m = 10; p->speed_kmh = 0; p->course_deg = M17L_RSRC_U16_NONE; p->hdop10 = 10; p->sats = 8; p->gsa_mode = 3; p->fix_ms = f_now(&R[i]) - age; }
static void deliver(int from)
{
    radio_t *r = &R[from];
    bool ack = r->type == 0 && r->n > 2 && r->buf[1] == M17L_VD_ACK;
    if (nl < LOGN) { log_t *l = &L[nl++]; l->t = T; l->from = from; l->dst = r->dst; l->type = r->type; l->n = (uint16_t)r->n;
        memcpy(l->d, r->buf, r->n < 200 ? r->n : 200); }
    for (int j = 0; j < N; j++) {
        if (j == from || !R[j].up || R[j].tok || (int)rnd(100) < loss[from][j] || (ack && drop_ack_from == from)) continue;
        m17l_apps_rx_packet(&R[j].a, r->own, r->dst, r->type, r->buf, r->n);
    }
}
void sx_run(uint32_t ms)
{
    for (uint32_t e = T + ms; (int32_t)(e - T) > 0; T += 20) {
        for (int i = 0; i < N; i++) if (R[i].up && R[i].tok && (int32_t)(T - R[i].done_at) >= 0) {
            deliver(i); R[i].last_tok = R[i].tok; R[i].tok = 0; R[i].res = true; R[i].have_res = true; }
        for (int i = 0; i < N; i++) if (R[i].up) m17l_apps_poll(&R[i].a);
    }
}
uint32_t sx_text(int i, uint64_t dst, const char *s) { return m17l_msgr_send_text(&R[i].a.msgr, dst, s, M17L_VIA_PACKET); }
int sx_state(int i, uint32_t local) { const m17l_msg_t *m = m17l_msgr_find(&R[i].a.msgr, local); return m ? m->state : -1; }
int sx_wire(int i, uint32_t local) { const m17l_msg_t *m = m17l_msgr_find(&R[i].a.msgr, local); return m ? m->wire_id : -1; }
int sx_tries(int i, uint32_t local) { const m17l_msg_t *m = m17l_msgr_find(&R[i].a.msgr, local); return m ? m->tries : -1; }
int sx_inbox(int i) { return R[i].a.msgr.n_inbox; }
int sx_notifies(int i) { return (int)R[i].notifies; }
int sx_rtx(int i) { return R[i].a.rc23.tx.state; }
void sx_share(int i, int mode, uint64_t gw, int fmt, int arm)
{ m17l_rcfg_t c = m17l_apps_rc23_dry(&R[i].a)->pol.cfg; c.sharing = (uint8_t)mode; c.gateway = gw; c.loc_format = (uint8_t)fmt; c.mode = M17L_RMODE_FIXED;
  c.fixed_s = 30; c.devtel = true; c.devtel_s = 300; if (m17l_apps_rc23_set_cfg(&R[i].a, &c) == 0 && arm) m17l_apps_rc23_arm(&R[i].a, true); }
void sx_unshare(int i) { m17l_apps_rc23_arm(&R[i].a, false); }
void sx_oldshare(int i) { R[i].a.msgr.set.share_location = true; m17l_apps_posrep_set(&R[i].a, 1, 1); }
int sx_manual(int i) { return m17l_apps_posrep_manual(&R[i].a); }
void sx_raw(int to, uint64_t src, uint64_t dst, int type, const uint8_t *d, size_t n) { m17l_apps_rx_packet(&R[to].a, src, dst, (uint8_t)type, d, n); }
int sx_nlog(void) { return nl; }
const log_t *sx_log(int i) { return &L[i]; }
