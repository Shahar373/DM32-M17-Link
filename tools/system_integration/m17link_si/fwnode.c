/* SPDX-License-Identifier: MIT */
/* Host shim around the REAL firmware messenger (firmware/apps/m17l_msgr.c, m17l_vd.c): one radio's messenger with a
 * scripted radio underneath (packet slot, channel busy, clock). Compiled on the host with the firmware's own sources,
 * with M17L_RELIABLE=1 or 0 (legacy). SIMULATION: the radio below the messenger is this file's stand-in; the messenger
 * state machine (retries, acks, dedup, states) is the firmware's. Nothing here transmits. */
#include "m17l_msgr.h"
#include "m17l_vd.h"
#include <stdlib.h>
#include <string.h>

#define QN 64
typedef struct { uint64_t dst; uint8_t type; uint8_t data[260]; size_t len; uint32_t tok; } txp_t;

typedef struct {
    m17l_msgr_t m;
    m17l_vd_tx_t vtx;
    uint64_t addr;
    uint32_t now;
    uint32_t next_tok;
    int busy;            /* the radio refuses (channel busy) */
    uint8_t why;
    txp_t q[QN];
    unsigned qh, qt;
    unsigned sent_total;
} fw_t;

static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    fw_t *f = c;
    if (f->busy) { f->why = M17L_WHY_BUSY; return 0; }
    if (f->qt - f->qh >= QN) { f->why = M17L_WHY_SLOT_BUSY; return 0; }
    txp_t *p = &f->q[f->qt++ % QN];
    p->dst = dst; p->type = type; p->len = n > sizeof p->data ? sizeof p->data : n;
    memcpy(p->data, d, p->len);
    p->tok = ++f->next_tok;
    f->sent_total++;
    return p->tok;
}
static uint64_t f_own(void *c) { return ((fw_t *)c)->addr; }
static uint32_t f_now(void *c) { return ((fw_t *)c)->now; }
static uint8_t f_why(void *c) { return ((fw_t *)c)->why; }

fw_t *fw_new(uint64_t addr, int receipts, int ask_receipt)
{
    fw_t *f = calloc(1, sizeof *f);
    f->addr = addr;
    m17l_msgr_ops_t ops = {0};
    ops.send_packet = f_send; ops.own = f_own; ops.now_ms = f_now; ops.why = f_why; ops.ctx = f;
    m17l_vd_tx_init(&f->vtx);
    m17l_msgr_init(&f->m, &ops, &f->vtx);
    f->m.set.receipts = receipts;
    f->m.set.ask_receipt = ask_receipt;
    f->m.set.via = M17L_VIA_PACKET;
    f->now = 1000;
    return f;
}
void fw_free(fw_t *f) { free(f); }
int fw_reliable_build(void) { return M17L_RELIABLE; }
void fw_set_now(fw_t *f, uint32_t ms) { f->now = ms; }
void fw_set_busy(fw_t *f, int b) { f->busy = b; }
void fw_poll(fw_t *f) { m17l_msgr_poll(f); }
uint32_t fw_send_text(fw_t *f, uint64_t dst, const char *t) { return m17l_msgr_send_text(&f->m, dst, t, M17L_VIA_PACKET); }
/* pops one packet the messenger handed to the radio; returns its length or -1 */
int fw_pop_tx(fw_t *f, uint64_t *dst, uint8_t *type, uint8_t *buf, uint32_t *tok)
{
    if (f->qh == f->qt) return -1;
    txp_t *p = &f->q[f->qh++ % QN];
    *dst = p->dst; *type = p->type; *tok = p->tok;
    memcpy(buf, p->data, p->len);
    return (int)p->len;
}
void fw_tx_result(fw_t *f, uint32_t tok, int sent) { m17l_msgr_tx_result(&f->m, tok, sent != 0); }
int fw_rx_packet(fw_t *f, uint64_t src, uint64_t dst, const uint8_t *d, size_t n) { return m17l_msgr_rx_packet(&f->m, src, dst, d, n); }
void fw_rx_sms(fw_t *f, uint64_t src, uint64_t dst, const char *t) { m17l_msgr_rx_sms(&f->m, src, dst, t); }
int fw_sent_count(fw_t *f) { return f->m.n_sent; }
/* newest first; fills state, tries, wire id, defers */
int fw_sent_at(fw_t *f, unsigned i, uint32_t *local, int *state, int *tries, int *wire, int *defers)
{
    const m17l_msg_t *m = m17l_msgr_sent_at(&f->m, i);
    if (!m) return 0;
    *local = m->local; *state = m->state; *wire = m->wire_id;
#if M17L_RELIABLE
    *tries = m->tries; *defers = m->defers;
#else
    *tries = 0; *defers = 0;
#endif
    return 1;
}
int fw_inbox_count(fw_t *f) { return f->m.n_inbox; }
int fw_inbox_text(fw_t *f, unsigned i, char *out, size_t cap, uint64_t *peer)
{
    const m17l_msg_t *m = m17l_msgr_inbox_at(&f->m, i);
    if (!m) return 0;
    strncpy(out, m->text, cap - 1); out[cap - 1] = 0; *peer = m->peer;
    return 1;
}
int fw_busy(fw_t *f) {
#if M17L_RELIABLE
    return m17l_msgr_reliable_busy(&f->m);
#else
    return 0;
#endif
}
int fw_set_host_owner(fw_t *f, int on)
{
#if defined(SI_HOST_OWNER) && M17L_RELIABLE
    f->m.host_owner = on ? 1 : 0;      /* a Gateway-role host is attached: the radio must not acknowledge (RELIABLE_MESSAGING 8.4) */
    return 1;
#else
    (void)f; (void)on; return 0;
#endif
}
uint32_t fw_counter(fw_t *f, int which)
{
    switch (which) {
    case 0: return f->m.c.rx_dup; case 1: return f->m.c.tx_packets; case 2: return f->m.c.rx_acks;
    case 3: return f->m.c.rx_vd; case 4: return f->m.c.tx_refused;
#if M17L_RELIABLE
    case 5: return f->m.rel.retries; case 6: return f->m.rel.acks_tx; case 7: return f->m.rel.late_acks;
    case 8: return f->m.rel.dup_reacked; case 9: return f->m.rel.deferred; case 10: return f->m.rel.unknown;
    case 11: return f->m.rel.stray_acks; case 12: return f->m.rel.ack_fallback;
#ifdef SI_HOST_OWNER
    case 13: return f->m.rel.ack_host_owned;
#endif
#endif
    default: return 0;
    }
}
