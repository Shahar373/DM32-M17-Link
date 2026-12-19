/* SPDX-License-Identifier: MIT */
/* Host-only vector generator: runs the REAL firmware messenger (firmware/apps/m17l_msgr.c + m17l_vd.c, built with
 * -DM17L_RELIABLE=1, firmware untouched) as a sender A and a receiver B over a scripted air, and prints every M17 packet
 * either radio would put on the air as JSON lines {n, from, src, dst, ptype, hex, event}. Nothing is transmitted.
 * Build: see sdr/tests/firmware_vectors/README.md. Output committed: firmware_reliable_vectors.json. */
#include "m17l_msgr.h"
#include "m17l_vd.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define A_ADDR 0x000000000A01ull
#define B_ADDR 0x000000000B02ull
typedef struct { m17l_msgr_t m; m17l_vd_tx_t vtx; uint64_t addr; uint32_t slot_until; uint32_t why; } node_t;
typedef struct { uint64_t src, dst; uint8_t type; uint8_t d[160]; size_t n; uint32_t tok, end; int from; int lost; } air_t;
static node_t N[2];
static uint32_t T = 100000, tok;
static air_t Q[16];
static unsigned nq, seq_no, lose_ack_n, seen_ack, lose_text_n, seen_text;
static const char *scenario;
static char counters[2048];
static void note(const char *name)
{
    size_t n = strlen(counters);
    snprintf(counters + n, sizeof counters - n, "%s\"%s\": {\"A_retries\": %u, \"A_acks_rx\": %u, \"B_acks_tx\": %u, \"B_dup_reacked\": %u, \"B_ack_host_owned\": %u, \"B_inbox\": %u}",
             n ? ", " : "", name, N[0].m.rel.retries, N[0].m.rel.acks_rx, N[1].m.rel.acks_tx, N[1].m.rel.dup_reacked,
             N[1].m.rel.ack_host_owned, N[1].m.n_inbox);
}

static void hex(const uint8_t *p, size_t n) { for (size_t i = 0; i < n; i++) printf("%02x", p[i]); }

static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    node_t *nd = c;
    int who = nd == &N[0] ? 0 : 1;
    if (T < nd->slot_until) { nd->why = M17L_WHY_SLOT_BUSY; return 0; }
    air_t *a = &Q[nq++];
    memset(a, 0, sizeof *a);
    a->src = nd->addr; a->dst = dst; a->type = type; a->n = n < sizeof a->d ? n : sizeof a->d;
    memcpy(a->d, d, a->n);
    a->tok = ++tok; a->from = who; a->end = T + 300; nd->slot_until = a->end;
    const char *ev = "other";
    m17l_vd_msg_t m;
    if (type == 0 && m17l_vd_decode(d, n, &m) > 0) {
        if (m.type == M17L_VD_ACK) { ev = "ack"; seen_ack++; if (lose_ack_n == seen_ack) a->lost = 1; }
        else if (m.type == M17L_VD_TEXT) { ev = seen_text++ ? "text_retry" : "text"; if (lose_text_n == seen_text) a->lost = 1; }
    } else if (type == 5) ev = "sms";
    printf("%s{\"scenario\": \"%s\", \"n\": %u, \"t_ms\": %u, \"from\": \"%s\", \"src\": %llu, \"dst\": %llu, \"ptype\": %u, "
           "\"event\": \"%s\", \"lost\": %s, \"hex\": \"", seq_no ? ",\n  " : "\n  ", scenario, seq_no, T - 100000u,
           who ? "B" : "A", (unsigned long long)a->src, (unsigned long long)dst, type, ev, a->lost ? "true" : "false");
    seq_no++;
    hex(d, n);
    printf("\"}");
    return a->tok;
}
static uint8_t f_why(void *c) { return (uint8_t)((node_t *)c)->why; }
static uint32_t f_now(void *c) { (void)c; return T; }
static uint64_t f_own(void *c) { return ((node_t *)c)->addr; }

static void step(void)
{
    for (unsigned i = 0; i < nq; i++) {
        air_t *a = &Q[i];
        if (!a->tok || T < a->end) continue;
        node_t *tx = &N[a->from];
        m17l_msgr_tx_result(&tx->m, a->tok, true);
        if (!a->lost)
            for (int j = 0; j < 2; j++)
                if (j != a->from) {
                    if (a->type == 0) m17l_msgr_rx_packet(&N[j].m, a->src, a->dst, a->d, a->n);
                    else if (a->type == 5) m17l_msgr_rx_sms(&N[j].m, a->src, a->dst, (const char *)a->d);
                }
        a->tok = 0;
    }
}
static void run(uint32_t ms) { for (uint32_t t = 0; t < ms; t += 50) { T += 50; step(); m17l_msgr_poll(&N[0].m); m17l_msgr_poll(&N[1].m); } }

static void boot(int i, uint64_t addr, int receipts)
{
    memset(&N[i], 0, sizeof N[i]);
    N[i].addr = addr;
    m17l_vd_tx_init(&N[i].vtx);
    m17l_msgr_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send; o.own = f_own; o.now_ms = f_now; o.why = f_why; o.ctx = &N[i];
    m17l_msgr_init(&N[i].m, &o, &N[i].vtx);
    N[i].m.set.receipts = receipts;
    N[i].m.set.ask_receipt = 1;
}
static void reset(const char *name, unsigned lose_text, unsigned lose_ack)
{
    scenario = name; T = 100000; tok = 0; nq = 0; seen_ack = seen_text = 0; lose_text_n = lose_text; lose_ack_n = lose_ack;
    boot(0, A_ADDR, 1); boot(1, B_ADDR, 1);
}

int main(void)
{
    printf("{\"generator\": \"gen_reliable_vectors.c over firmware/apps m17l_msgr.c + m17l_vd.c, M17L_RELIABLE=1, HOST SIMULATION\", "
           "\"addresses\": {\"A\": %llu, \"B\": %llu}, \"packets\": [", (unsigned long long)A_ADDR, (unsigned long long)B_ADDR);
    reset("delivery", 0, 0);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "hello B", M17L_VIA_PACKET);
    run(3000);
    reset("lost_ack_then_duplicate_ack", 0, 1);       /* B's first ACK is lost: A retries, B re-acknowledges (result 1) */
    m17l_msgr_send_text(&N[0].m, B_ADDR, "retry me", M17L_VIA_PACKET);
    run(20000);
    reset("lost_text_then_retry", 1, 0);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "second chance", M17L_VIA_PACKET);
    run(20000);
    reset("utf8", 0, 0);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "\xD7\xA9\xD7\x9C\xD7\x95\xD7\x9D 73", M17L_VIA_PACKET);
    run(3000);
    reset("broadcast", 0, 0);                          /* never asks for a receipt, never acknowledged, never retried */
    m17l_msgr_send_text(&N[0].m, 0xFFFFFFFFFFFFull, "CQ all", M17L_VIA_PACKET);
    run(20000);
    /* The Gateway/SDR form of a reliable text (VD with ACKREQ|DST and a wire id, built by sdr modem_tx.vd_text_wire, bytes pasted
     * here) is received by the real firmware messenger B, which must show it once and acknowledge it (result 0), and acknowledge
     * a repeat (result 1) without showing it again. */
    static const uint8_t gw_text[] = {0xd1,0x01,0x03,0x12,0x34,0x00,0x00,0x00,0x00,0x0b,0x02,0x10,'g','a','t','e','w','a','y',' ','t','o',' ','r','a','d','i','o',0x0f,0xb3};
    reset("gateway_form_text_to_firmware", 0, 0);
    m17l_msgr_rx_packet(&N[1].m, A_ADDR, B_ADDR, gw_text, sizeof gw_text);
    run(2000);
    m17l_msgr_rx_packet(&N[1].m, A_ADDR, B_ADDR, gw_text, sizeof gw_text);      /* the Gateway's retry */
    run(2000);
    fprintf(stderr, "inbox on B after text+repeat: %u\n", N[1].m.n_inbox);
    note("gateway_form_text_to_firmware");
    /* PR #45/#46: a gateway-role host is attached to B (m17l_msgr_set_host_owner). B shows the text but sends NO receipt; the
     * sender's retries are therefore heard by the gateway/SDR as repeats of the same wire id. Receipts belong to the host. */
    reset("host_owned_radio_text", 0, 0);
    m17l_msgr_set_host_owner(&N[1].m, true);
    m17l_msgr_send_text(&N[0].m, B_ADDR, "host owns the receipt", M17L_VIA_PACKET);
    run(20000);
    note("host_owned_radio_text");
    reset("host_owned_gateway_text", 0, 0);
    m17l_msgr_set_host_owner(&N[1].m, true);
    m17l_msgr_rx_packet(&N[1].m, A_ADDR, B_ADDR, gw_text, sizeof gw_text);
    run(2000);
    m17l_msgr_rx_packet(&N[1].m, A_ADDR, B_ADDR, gw_text, sizeof gw_text);
    run(2000);
    note("host_owned_gateway_text");
    printf("\n], \"counters\": {%s}}\n", counters);
    return 0;
}
