/* SPDX-License-Identifier: MIT */
/* Host test: the DATA ONLY receiver inside the apps layer (M17L_DATAONLY + M17L_RELIABLE, docs/post-rc1/APL_FIRMWARE_POLICY.md).
 * SIMULATION: a fake radio with one packet slot; nothing transmits. */
#include "m17l_apps.h"
#include "m17l_vd.h"

#include <stdio.h>
#include <string.h>

#if !M17L_DATAONLY || !M17L_RELIABLE
#error "build with -DM17L_DATAONLY=1 -DM17L_RELIABLE=1"
#endif

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define ME 0x000000123456ull
#define PEER 0x000000ABCDEFull

static struct {
    uint32_t now, next_tok, pending;
    bool result_ready, result_sent, tx_ok;
    unsigned sends;
    uint64_t dst;
    uint8_t type, data[M17L_VD_MSG_MAX];
    size_t len;
} R;

static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    (void)c;
    if (R.pending != 0)
        return 0;
    R.sends++;
    R.dst = dst;
    R.type = type;
    R.len = n < sizeof R.data ? n : sizeof R.data;
    memcpy(R.data, d, R.len);
    R.pending = ++R.next_tok;
    return R.pending;
}
static bool f_result(void *c, uint32_t *tok, bool *sent)
{
    (void)c;
    if (!R.result_ready || R.pending == 0)
        return false;
    *tok = R.pending;
    *sent = R.result_sent;
    R.pending = 0;
    R.result_ready = false;
    return true;
}
static uint64_t f_own(void *c) { (void)c; return ME; }
static uint32_t f_now(void *c) { (void)c; return R.now; }
static bool f_tx_ok(void *c) { (void)c; return R.tx_ok; }

static bool g_host;
static bool f_host(void *c) { (void)c; return g_host; }

static m17l_apps_t A;

static void boot(void)
{
    m17l_apps_ops_t o;
    memset(&o, 0, sizeof o);
    memset(&R, 0, sizeof R);
    R.now = 1000000;
    R.tx_ok = true;
    o.send_packet = f_send;
    o.packet_result = f_result;
    o.own = f_own;
    o.now_ms = f_now;
    o.posrep_tx_ok = f_tx_ok;
    o.host_gateway = f_host;
    g_host = false;
    m17l_apps_init(&A, &o);
    A.msgr.set.receipts = true;             /* off by default: then nothing is answered (test_m17l_fp2.c) */
}

static void run_ms(uint32_t ms)
{
    for (uint32_t t = 0; t < ms; t += 100) {
        R.now += 100;
        m17l_apps_poll(&A);
    }
}

/* the sender's fragments, each fed as a received RAW packet; returns the fragment count */
static uint8_t msg[M17L_MSGR_TEXT];     /* a text the radio's inbox holds: the only kind of message it takes in (FP2, F-04) */
#define FRAG 30u
static int feed_message(uint16_t id, uint32_t from_idx, int last_ack_req)
{
    aplm_tx_t tx;
    int n = aplm_tx_begin(&tx, id, APLM_KIND_TEXT, msg, sizeof msg, NULL, 0, FRAG);
    for (int i = (int)from_idx; i < n; i++) {
        uint8_t f[128];
        int fl = aplm_tx_fragment(&tx, (uint16_t)i, APLM_F_ACK_MODE | (last_ack_req && i == n - 1 ? APLM_F_ACK_REQ : 0), f, sizeof f);
        m17l_apps_rx_packet(&A, PEER, ME, 0x00, f, (size_t)fl);
        run_ms(100);
    }
    return n;
}

int main(void)
{
    for (unsigned i = 0; i < sizeof msg; i++)
        msg[i] = (uint8_t)('a' + i % 26u);

    /* a message arrives; the radio acknowledges it by packet, to its sender, through the one packet slot */
    boot();
    feed_message(7, 0, 1);
    run_ms(500);
    CHECK(A.dataonly.delivered == 1 && A.dataonly.rx.msg_len == sizeof msg && memcmp(A.dataonly.rx.buf, msg, sizeof msg) == 0);
    CHECK(R.sends == 1 && R.dst == PEER && R.type == 0x00 && R.len >= 6 && (R.data[0] >> 4) == 1 && (R.data[0] & 15) == APLM_T_ACK);
    CHECK(R.data[1] & APLM_F_COMPLETE);
    R.result_ready = true; R.result_sent = true; run_ms(200);
    CHECK(A.dataonly.acks_sent == 1 && A.dataonly.tok == 0);
    CHECK(A.msgr.n_inbox == 1 && strlen(A.msgr.inbox[0].text) == sizeof msg && memcmp(A.msgr.inbox[0].text, msg, sizeof msg) == 0);

    /* a repeat of the message: confirmed again, never delivered twice */
    feed_message(7, 0, 1);
    run_ms(500);
    CHECK(A.dataonly.delivered == 1 && A.msgr.n_inbox == 1 && R.sends == 2);
    R.result_ready = true; R.result_sent = false; run_ms(200);
    CHECK(A.dataonly.ack_failed == 1);                             /* a refused acknowledgement is counted, not retried by itself */

    /* the packet slot is busy with a message of the radio's own: the acknowledgement waits, then goes */
    boot();
    A.msgr.set.ask_receipt = true;
    CHECK(m17l_msgr_send_text(&A.msgr, PEER, "own", M17L_VIA_PACKET) != 0);
    feed_message(9, 0, 1);
    run_ms(300);
    CHECK(R.sends == 1 && R.len > 6 && R.data[0] == M17L_VD_MAGIC);   /* the message first (VD), the APL ack is not out yet */
    CHECK(A.dataonly.ack_len != 0);

    /* radio not free for a transmission of its own (a call, a host session): the acknowledgement waits */
    boot();
    R.tx_ok = false;
    feed_message(11, 0, 1);
    run_ms(2000);
    CHECK(R.sends == 0 && A.dataonly.ack_len != 0);
    R.tx_ok = true;
    run_ms(300);
    CHECK(R.sends == 1);

    /* a stalled partial is dropped after the TTL; a VD or SMS packet is not taken for APL */
    boot();
    feed_message(13, 0, 0);                                        /* no ACKREQ: no answer */
    uint8_t half[128];
    aplm_tx_t tx;
    int n = aplm_tx_begin(&tx, 14, APLM_KIND_TEXT, msg, sizeof msg, NULL, 0, FRAG);
    CHECK(n > 2);
    int fl = aplm_tx_fragment(&tx, 0, 0, half, sizeof half);
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, half, (size_t)fl);
    run_ms(100);
    CHECK(A.dataonly.rx.active);
    run_ms(M17L_DATAONLY_PARTIAL_TTL_MS + 1000);
    CHECK(!A.dataonly.rx.active && A.dataonly.rx.st.evicted >= 1);
    m17l_vd_msg_t t;
    uint8_t b[M17L_VD_MSG_MAX];
    memset(&t, 0, sizeof t);
    t.type = M17L_VD_TEXT;
    t.id = 5;
    CHECK(m17l_vd_set_text(&t, "hello") && m17l_vd_encode(&t, b) > 0);
    unsigned pk = A.dataonly.packets, in = A.msgr.n_inbox;
    m17l_apps_rx_packet(&A, PEER, ME, 0x00, b, (size_t)m17l_vd_encode(&t, b));
    run_ms(200);
    CHECK(A.dataonly.packets == pk && A.msgr.n_inbox == in + 1u);

    /* a gateway host on the cable owns acknowledgements: neither an APL ack nor a VD receipt comes from the radio */
    boot();
    g_host = true;
    feed_message(31, 0, 1);
    run_ms(3000);
    CHECK(A.dataonly.host_owned > 0 && A.dataonly.delivered == 0 && A.dataonly.ack_len == 0 && R.sends == 0);
    g_host = false;                                                /* the host leaves: the radio answers again */
    feed_message(32, 0, 1);
    run_ms(3000);
    R.result_sent = true;
    R.result_ready = true;
    run_ms(500);
    CHECK(A.dataonly.delivered == 1 && A.dataonly.acks_sent == 1 && R.sends == 1);

    printf("test_m17l_apps_dataonly: %d checks, %d failures; sizeof(m17l_apps_dataonly_t)=%zu\n", checks, fails, sizeof(m17l_apps_dataonly_t));
    return fails != 0;
}
