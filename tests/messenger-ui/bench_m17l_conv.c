/* SPDX-License-Identifier: MIT */
/*
 * Phase 19A: the work behind one Chats redraw at the store's maximum (12 received + 8 sent, 20 conversations, a draft):
 * m17l_conv_list once and m17l_conv_summary for 6 visible rows, plus one chat's thread and a search. HOST timing on
 * the build machine (x86): it shows how the cost grows, not the radio's time (CK803S, docs/phase19a/MEMORY_REPORT.md).
 *   make -C tests/messenger-ui bench
 */
#define _POSIX_C_SOURCE 199309L
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "m17l_apps.h"
#include "m17l_conv.h"

static uint32_t now = 1000, tok;
static uint32_t f_send(void *c, uint64_t d, uint8_t t, const uint8_t *p, size_t n) { (void)c, (void)d, (void)t, (void)p, (void)n; return ++tok; }
static uint64_t f_own(void *c) { (void)c; uint64_t v = 0; m17l_addr_parse("N0SIM", &v); return v; }
static uint32_t f_now(void *c) { (void)c; return now; }

static double ns(struct timespec a, struct timespec b) { return (b.tv_sec - a.tv_sec) * 1e9 + (b.tv_nsec - a.tv_nsec); }

int main(void)
{
    static m17l_msgr_t M;
    static m17l_conv_state_t S;
    m17l_msgr_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send, o.own = f_own, o.now_ms = f_now;
    m17l_msgr_init(&M, &o, NULL);
    m17l_conv_state_init(&S);
    char call[10], text[80];
    for (int i = 0; i < 12; i++) {
        uint64_t v = 0;
        snprintf(call, sizeof call, "4X%02dIN", i);
        m17l_addr_parse(call, &v);
        snprintf(text, sizeof text, "Message %d הודעה ארוכה במיוחד כדי למלא את השורה", i);
        now += 1000;
        m17l_msgr_rx_sms(&M, v, f_own(NULL), text);
    }
    for (int i = 0; i < 8; i++) {
        uint64_t v = 0;
        snprintf(call, sizeof call, "4X%02dOUT", i);
        m17l_addr_parse(call, &v);
        now += 1000;
        uint32_t l = m17l_msgr_send_text(&M, v, "Reply", M17L_VIA_PACKET);
        const m17l_msg_t *e = m17l_msgr_find(&M, l);
        if (e != NULL)
            m17l_msgr_tx_result_why(&M, e->tok, true, 0);
    }
    uint64_t draft = 0;
    m17l_addr_parse("4X99DR", &draft);
    uint8_t rows[M17L_CONV_ROWS], th[M17L_CONV_ROWS];
    enum { N = 20000 };
    unsigned n = 0;
    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    for (int k = 0; k < N; k++) {
        n = m17l_conv_list(&M, &S, M17L_CF_ALL, draft, now, rows);
        for (unsigned r = 0; r < 6 && r < n; r++) {
            m17l_conv_sum_t s;
            m17l_conv_summary(&M, &S, m17l_conv_row_peer(&M, rows[r], draft), draft, now, &s);
        }
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    printf("chats redraw work (list + 6 summaries, %u conversations): %.0f ns (HOST x86)\n", n, ns(t0, t1) / N);
    clock_gettime(CLOCK_MONOTONIC, &t0);
    for (int k = 0; k < N; k++)
        n = m17l_conv_thread(&M, m17l_conv_row_peer(&M, rows[0], draft), th);
    clock_gettime(CLOCK_MONOTONIC, &t1);
    printf("one chat's thread: %.0f ns (HOST x86)\n", ns(t0, t1) / N);
    clock_gettime(CLOCK_MONOTONIC, &t0);
    for (int k = 0; k < N; k++)
        n = m17l_conv_search(&M, "ארוכה", NULL, NULL, rows);
    clock_gettime(CLOCK_MONOTONIC, &t1);
    printf("search over 20 messages (%u found): %.0f ns (HOST x86)\n", n, ns(t0, t1) / N);
    return 0;
}
