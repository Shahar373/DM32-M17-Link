/* SPDX-License-Identifier: MIT */
/* Host tests for the firmware TNC state machine (firmware/host_interface). SIMULATION only. */
#include "m17_tnc.h"

#include <stdio.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

/* ---- fake radio ---- */
static struct {
    uint32_t now;
    uint8_t out[8192]; size_t out_len;
    int packets, stream_begin, stream_frames, stream_end, stream_aborted;
    uint8_t last_head[4]; size_t last_nhead; uint8_t last_data[900]; size_t last_len; uint8_t last_lsf[30];
    bool confirm, modem_full, rx_inv, tx_inv;
    uint16_t last_fn; bool last_eos;
} R;

static uint32_t now_ms(void *c) { (void)c; return R.now; }
static void host_write(void *c, const uint8_t *d, size_t n) { (void)c; if (R.out_len + n <= sizeof R.out) { memcpy(R.out + R.out_len, d, n); R.out_len += n; } }
static bool tx_packet(void *c, const uint8_t lsf[30], const uint8_t *h, size_t nh, const uint8_t *d, size_t n)
{ (void)c; R.packets++; memcpy(R.last_lsf, lsf, 30); if (nh) memcpy(R.last_head, h, nh); R.last_nhead = nh; memcpy(R.last_data, d, n); R.last_len = n; return true; }
static bool tx_begin(void *c, const uint8_t lsf[30]) { (void)c; (void)lsf; R.stream_begin++; return true; }
static bool tx_frame(void *c, uint16_t fn, bool eos, const uint8_t p[16]) { (void)c; (void)p; if (R.modem_full) return false; R.stream_frames++; R.last_fn = fn; R.last_eos = eos; return true; }
static void tx_end(void *c, bool aborted) { (void)c; R.stream_end++; if (aborted) R.stream_aborted++; }
static bool confirmed(void *c) { (void)c; return R.confirm; }
static void polarity(void *c, bool r, bool t) { (void)c; R.rx_inv = r; R.tx_inv = t; }

static const m17_tnc_hal_t HAL = {now_ms, host_write, tx_packet, tx_begin, tx_frame, tx_end, confirmed, polarity, NULL, NULL, NULL, NULL, NULL};
/* "N0CALL" in base-40 */
static uint64_t enc(const char *s) { uint64_t v = 0; size_t n = strlen(s);
    for (size_t i = n; i-- > 0;) { char ch = s[i]; int k = ch >= 'A' && ch <= 'Z' ? ch - 'A' + 1 : ch >= '0' && ch <= '9' ? ch - '0' + 27 : ch == '-' ? 37 : ch == '/' ? 38 : 39; v = v * 40 + (uint64_t)k; } return v; }

static void send(m17_tnc_t *t, uint8_t port, uint8_t cmd, const uint8_t *p, size_t n)
{
    static uint8_t buf[KISS_ENCODED_MAX(1100)];
    size_t k = kiss_encode(port, cmd, p, n, buf, sizeof buf);
    m17_tnc_host_bytes(t, buf, k);
}

static int out_frames(uint8_t frames[][KISS_MAX_FRAME], size_t *lens, int max)
{
    kiss_decoder_t d; kiss_decoder_init(&d);
    int k = 0; size_t off = 0;
    while (off < R.out_len) { size_t u = 0;
        if (kiss_decoder_feed(&d, R.out + off, R.out_len - off, &u) == KISS_DEC_FRAME && k < max) { memcpy(frames[k], d.frame, d.frame_len); lens[k++] = d.frame_len; }
        off += u; }
    R.out_len = 0;
    return k;
}
static uint8_t F[16][KISS_MAX_FRAME]; static size_t L[16];

static void make_lsf(uint8_t lsf[30], uint64_t src, bool stream, uint8_t extra13)
{
    memset(lsf, 0, 30); memset(lsf, 0xFF, 6);
    for (int i = 0; i < 6; i++) lsf[6 + i] = (uint8_t)(src >> (40 - 8 * i));
    lsf[13] = (uint8_t)((stream ? 0x05 : 0x02) | extra13);
    uint16_t c = m17kiss_crc16(lsf, 28); lsf[28] = (uint8_t)(c >> 8); lsf[29] = (uint8_t)c;
}

static void ctl(m17_tnc_t *t, uint8_t op, const uint8_t *a, size_t n)
{
    uint8_t b[80]; size_t k = m17l_ctl_build(op, 1, a, n, b, sizeof b); send(t, 0, KISS_CMD_SETHARDWARE, b, k);
}

static m17_tnc_t T;
static const uint32_t ALLCAPS = M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_STREAM | M17L_CAP_TX_PACKET;

static void arm(m17_tnc_t *t)
{
    ctl(t, M17L_OP_TX_ARM_REQUEST, NULL, 0);
    R.confirm = true; m17_tnc_poll(t); R.confirm = false;
    R.out_len = 0;
}

/* ---- the radio's side of the status extension, faked ---- */
static m17_tnc_radio_t RS;
static void radio_status(void *c, m17_tnc_radio_t *o) { (void)c; *o = RS; }
static bool ext_begin(void *c, const uint8_t lsf[30]) { (void)c; (void)lsf; R.stream_begin++; RS.busy = true; return true; }

static uint32_t be32(const uint8_t *p) { return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3]; }

/* GET_STATUS through the cable; returns the answer's argument bytes (after the 8-byte control header) */
static const uint8_t *status(m17_tnc_t *t, size_t *len)
{
    R.out_len = 0;
    ctl(t, M17L_OP_GET_STATUS, NULL, 0);
    int k = out_frames(F, L, 16);
    CHECK(k == 1 && F[0][6] == (M17L_OP_GET_STATUS | 0x80));
    *len = L[0] - 8;
    return F[0] + 8;
}

static void stream_burst(m17_tnc_t *t, const uint8_t lsf[30], int frames)
{
    uint8_t fb[26];
    m17kiss_stream_frame_t f; memset(&f, 0, sizeof f);
    send(t, 2, 0, lsf, 30);
    for (int i = 0; i < frames; i++) {
        f.fn = (uint16_t)i; f.eos = i == frames - 1; R.now += 40;
        m17kiss_stream_frame_pack(&f, fb); send(t, 2, 0, fb, 26);
    }
}

static void test_status_ext(uint64_t me)
{
    m17_tnc_hal_t hal = HAL;
    hal.tx_stream_begin = ext_begin;
    hal.radio_status = radio_status;
    m17_tnc_config_t cfg = {me, 5, ALLCAPS | M17L_CAP_STATUS_EXT, 10, "fw", "prof"};
    static m17_tnc_t X;
    size_t n;
    const uint8_t *a;
    uint8_t lsf[30];

    memset(&R, 0, sizeof R);
    memset(&RS, 0, sizeof RS);
    RS.valid = M17_TNC_RS_ZERO_FILL | M17_TNC_RS_BUSY | M17_TNC_RS_QUEUE | M17_TNC_RS_INHIBIT | M17_TNC_RS_DENY;
    RS.zero_fill = 7; RS.capacity = 8;
    m17_tnc_init(&X, &hal, &cfg);

    /* GET_INFO: v1 fields, then version 1, CAN, own address */
    R.out_len = 0;
    ctl(&X, M17L_OP_GET_INFO, NULL, 0);
    CHECK(out_frames(F, L, 16) == 1);
    const uint8_t *e = F[0] + 8 + 7 + 1 + 2 + 1 + 4;   /* version, caps, max s, "fw", "prof" */
    CHECK(L[0] == 8 + 7 + 3 + 5 + 8 && e[0] == 1 && e[1] == 5);
    uint64_t own = 0; for (int i = 0; i < 6; i++) own = (own << 8) | e[2 + i];
    CHECK(own == me);

    /* GET_STATUS before any TX: 27 + 17 bytes, the radio's zero-fill count, no result */
    a = status(&X, &n);
    CHECK(n == M17_TNC_STATUS_V1_LEN + M17_TNC_STATUS_EXT_LEN);
    e = a + M17_TNC_STATUS_V1_LEN;
    CHECK(e[0] == M17_TNC_STATUS_EXT_VERSION && e[1] == 0 && be32(e + 2) == 7 && be32(e + 6) == 0 && e[10] == 5 && e[11] == 0);
    CHECK(e[12] == M17_TNC_RESULT_NONE && e[13] == 0 && e[14] == 0 && e[15] == 8 && e[16] == RS.valid);

    /* not armed: refused, and the reason says so */
    make_lsf(lsf, me, true, 0);
    send(&X, 2, 0, lsf, 30);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(R.stream_begin == 0 && e[11] == M17_TNC_REFUSE_NOT_ARMED && e[12] == M17_TNC_RESULT_REFUSED && e[13] == 1);
    arm(&X);

    /* TX inhibit on the radio: refused before the radio is asked, and the flag is up */
    RS.inhibit = true;
    send(&X, 2, 0, lsf, 30);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(R.stream_begin == 0 && e[11] == M17_TNC_REFUSE_INHIBIT && (e[1] & M17_TNC_ST_TX_INHIBIT));
    RS.inhibit = false;

    /* a stream to its EOS: on air until the radio has finished, then SENT and counted (CR-005) */
    stream_burst(&X, lsf, 3);
    CHECK(X.state == M17_TNC_IDLE && X.draining);
    a = status(&X, &n);
    e = a + M17_TNC_STATUS_V1_LEN;
    CHECK(a[2] == 0 && (e[1] & M17_TNC_ST_ON_AIR) && be32(e + 6) == 0);   /* stream_active 0, still on air */
    send(&X, 2, 0, lsf, 30);                                               /* the next one waits for it */
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(R.stream_begin == 1 && e[11] == M17_TNC_REFUSE_STILL_ON_AIR);
    RS.busy = false; RS.ended_well = true;
    m17_tnc_poll(&X);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(!X.draining && !(e[1] & M17_TNC_ST_ON_AIR) && be32(e + 6) == 1 && e[12] == M17_TNC_RESULT_SENT);
    uint8_t seq = e[13];

    /* the radio zero-filled during the next one (CR-003): aired, but reported */
    stream_burst(&X, lsf, 2);
    RS.zero_fill += 2; RS.busy = false; RS.ended_well = true;
    m17_tnc_poll(&X);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(be32(e + 2) == 9 && be32(e + 6) == 2 && e[12] == M17_TNC_RESULT_SENT_ZERO_FILL && e[13] == (uint8_t)(seq + 1));

    /* the radio refuses on its own (busy channel) while the host streams: the TNC stops taking frames */
    send(&X, 2, 0, lsf, 30);
    CHECK(X.state == M17_TNC_STREAM);
    RS.busy = false; RS.ended_well = false; RS.deny = M17_TNC_REFUSE_BUSY_CHANNEL;
    m17_tnc_poll(&X);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(X.state == M17_TNC_IDLE && e[12] == M17_TNC_RESULT_REFUSED && e[11] == M17_TNC_REFUSE_BUSY_CHANNEL);
    CHECK(be32(e + 6) == 2);
    RS.deny = 0;

    /* the radio ends a stream after its EOS without airing it all: not SENT */
    stream_burst(&X, lsf, 2);
    RS.busy = false; RS.ended_well = false;
    m17_tnc_poll(&X);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[12] == M17_TNC_RESULT_RADIO_ENDED && be32(e + 6) == 2);

    /* ABORT and the watchdog report as such */
    send(&X, 2, 0, lsf, 30);
    ctl(&X, M17L_OP_ABORT, NULL, 0);
    RS.busy = false;
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[12] == M17_TNC_RESULT_ABORTED);
    send(&X, 2, 0, lsf, 30);
    R.now += 200; m17_tnc_poll(&X);
    RS.busy = false;
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[12] == M17_TNC_RESULT_UNDERRUN);

    /* a full radio queue drops the frame and says so */
    send(&X, 2, 0, lsf, 30);
    R.modem_full = true;
    uint8_t fb[26]; m17kiss_stream_frame_t f; memset(&f, 0, sizeof f); m17kiss_stream_frame_pack(&f, fb);
    send(&X, 2, 0, fb, 26); R.modem_full = false;
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[11] == M17_TNC_REFUSE_QUEUE_FULL);
    m17_tnc_disarm(&X);
    RS.busy = false;

    /* a packet handed to the radio */
    arm(&X);
    send(&X, 0, 0, (const uint8_t *)"hi", 2);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[12] == M17_TNC_RESULT_PACKET_QUEUED);

    /* fields the radio does not report are unknown, not zero */
    RS.valid = M17_TNC_RS_BUSY;
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(be32(e + 2) == 0xFFFFFFFFu && e[14] == 0xFF && e[15] == 0xFF && e[16] == M17_TNC_RS_BUSY);

    /* without the capability: exactly the v1 answers */
    cfg.capabilities = ALLCAPS;
    m17_tnc_init(&X, &hal, &cfg);
    status(&X, &n);
    CHECK(n == M17_TNC_STATUS_V1_LEN);
    R.out_len = 0;
    ctl(&X, M17L_OP_GET_INFO, NULL, 0);
    CHECK(out_frames(F, L, 16) == 1 && L[0] == 8 + 7 + 3 + 5);
}

/* Cycle 2 reliability (Session 2): cancel during drain, abort then a new LSF, repeated refusals, a full radio queue
 * and recovery, counter wrap, and a TNC restart under a host */
static int refuse_begin;
static bool rel_begin(void *c, const uint8_t lsf[30])
{
    (void)c; (void)lsf;
    if (refuse_begin > 0) { refuse_begin--; return false; }
    R.stream_begin++; RS.busy = true; return true;
}

static void test_reliability(uint64_t me)
{
    m17_tnc_hal_t hal = HAL;
    hal.tx_stream_begin = rel_begin;
    hal.radio_status = radio_status;
    m17_tnc_config_t cfg = {me, 5, ALLCAPS | M17L_CAP_STATUS_EXT, 10, "fw", "prof"};
    static m17_tnc_t X;
    size_t n;
    const uint8_t *e;
    uint8_t lsf[30];

    memset(&R, 0, sizeof R);
    memset(&RS, 0, sizeof RS);
    RS.valid = M17_TNC_RS_ZERO_FILL | M17_TNC_RS_BUSY | M17_TNC_RS_QUEUE | M17_TNC_RS_INHIBIT | M17_TNC_RS_DENY;
    RS.capacity = 8;
    m17_tnc_init(&X, &hal, &cfg);
    arm(&X);
    make_lsf(lsf, me, true, 0);

    /* ABORT after the EOS frame, while the radio drains: the radio is told to stop, the result is ABORTED */
    stream_burst(&X, lsf, 3);
    CHECK(X.draining && R.stream_end == 1 && R.stream_aborted == 0);
    ctl(&X, M17L_OP_ABORT, NULL, 0);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(!X.draining && R.stream_aborted == 1 && e[12] == M17_TNC_RESULT_ABORTED && X.c.tx_aborted == 1);

    /* ... and a new LSF while the radio still winds down is refused (7), then accepted once it is idle */
    send(&X, 2, 0, lsf, 30);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(R.stream_begin == 1 && e[11] == M17_TNC_REFUSE_STILL_ON_AIR && X.state == M17_TNC_IDLE);
    RS.busy = false;
    m17_tnc_poll(&X);
    send(&X, 2, 0, lsf, 30);
    CHECK(R.stream_begin == 2 && X.state == M17_TNC_STREAM);
    ctl(&X, M17L_OP_ABORT, NULL, 0);                 /* aborted mid-stream: the classic path */
    CHECK(X.state == M17_TNC_IDLE && R.stream_aborted == 2);
    RS.busy = false;

    /* disarm during the drain stops it too */
    stream_burst(&X, lsf, 2);
    CHECK(X.draining);
    ctl(&X, M17L_OP_TX_DISARM, NULL, 0);
    CHECK(!X.draining && !X.armed && R.stream_aborted == 3);
    RS.busy = false;
    arm(&X);

    /* the radio refusing begin, many times: each refused with 10, nothing left open, then a stream goes through */
    uint32_t refused0 = X.c.tx_refused;
    refuse_begin = 50;
    for (int i = 0; i < 50; i++) send(&X, 2, 0, lsf, 30);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(X.c.tx_refused == refused0 + 50 && X.state == M17_TNC_IDLE && !X.draining && e[11] == M17_TNC_REFUSE_RADIO);
    stream_burst(&X, lsf, 2);
    RS.busy = false; RS.ended_well = true;
    m17_tnc_poll(&X);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[12] == M17_TNC_RESULT_SENT);

    /* the radio's queue full: those frames are refused (11) and dropped, the stream goes on, later frames pass */
    uint8_t fb[26];
    m17kiss_stream_frame_t f; memset(&f, 0, sizeof f);
    send(&X, 2, 0, lsf, 30);
    int before = R.stream_frames;
    R.modem_full = true;
    for (int i = 0; i < 3; i++) { f.fn = (uint16_t)i; R.now += 40; m17kiss_stream_frame_pack(&f, fb); send(&X, 2, 0, fb, 26); }
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(R.stream_frames == before && e[11] == M17_TNC_REFUSE_QUEUE_FULL && X.state == M17_TNC_STREAM);
    R.modem_full = false;
    f.fn = 3; f.eos = true; R.now += 40; m17kiss_stream_frame_pack(&f, fb); send(&X, 2, 0, fb, 26);
    CHECK(R.stream_frames == before + 1 && X.draining);
    RS.busy = false; RS.ended_well = true;
    m17_tnc_poll(&X);

    /* counters wrap: result_seq is a u8 and wraps to 0; zero_fill passes the radio's u32 through */
    X.result_seq = 255;
    RS.zero_fill = 0xFFFFFFFEu;
    send(&X, 0, 0, (const uint8_t *)"hi", 2);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[13] == 0 && be32(e + 2) == 0xFFFFFFFEu);
    X.c.tx_completed = 0xFFFFFFFFu;
    stream_burst(&X, lsf, 1);
    RS.busy = false; RS.ended_well = true; RS.zero_fill = 0xFFFFFFFEu;
    m17_tnc_poll(&X);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(be32(e + 6) == 0 && e[12] == M17_TNC_RESULT_SENT);

    /* the radio restarts (a fresh TNC) under a host: disarmed, idle, no stale result */
    m17_tnc_init(&X, &hal, &cfg);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(!X.armed && X.state == M17_TNC_IDLE && !X.draining && e[12] == M17_TNC_RESULT_NONE && e[13] == 0);
    send(&X, 2, 0, lsf, 30);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[11] == M17_TNC_REFUSE_NOT_ARMED);
}


/* S2-B (Phase 9): result ownership. v3 status bytes 17..23 carry one result per stream transaction (stream_id) and
 * one per packet transaction (packet_id). A packet, a queue-full frame or a second LSF refused while a stream is on
 * air must never become that stream's result */
#define V3_SID 17
#define V3_SRES 18
#define V3_SREF 19
#define V3_SDROP 20
#define V3_PID 21
#define V3_PRES 22
#define V3_PREF 23
static void test_result_ownership(uint64_t me)
{
    m17_tnc_hal_t hal = HAL;
    hal.tx_stream_begin = rel_begin;
    hal.radio_status = radio_status;
    m17_tnc_config_t cfg = {me, 5, ALLCAPS | M17L_CAP_STATUS_EXT, 10, "fw", "prof"};
    static m17_tnc_t X;
    size_t n;
    const uint8_t *e;
    uint8_t lsf[30], fb[26];
    m17kiss_stream_frame_t f;

    memset(&R, 0, sizeof R);
    memset(&RS, 0, sizeof RS);
    refuse_begin = 0;
    RS.valid = M17_TNC_RS_ZERO_FILL | M17_TNC_RS_BUSY | M17_TNC_RS_QUEUE | M17_TNC_RS_INHIBIT | M17_TNC_RS_DENY;
    RS.capacity = 8;
    m17_tnc_init(&X, &hal, &cfg);
    make_lsf(lsf, me, true, 0);

    /* the layout: 24 extension bytes, version 3, v2 bytes in their places; nothing yet */
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(n == M17_TNC_STATUS_V1_LEN + 24 && e[0] == 3);
    CHECK(e[V3_SID] == 0 && e[V3_SRES] == M17_TNC_RESULT_NONE && e[V3_PID] == 0 && e[V3_PRES] == M17_TNC_RESULT_NONE);

    /* a refused stream (not armed) is a stream transaction with its own id and result */
    send(&X, 2, 0, lsf, 30);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_SID] == 1 && e[V3_SRES] == M17_TNC_RESULT_REFUSED && e[V3_SREF] == M17_TNC_REFUSE_NOT_ARMED);
    CHECK(e[V3_PID] == 0);
    arm(&X);

    /* a stream in progress reads NONE (open), then NONE while draining, then its own result */
    send(&X, 2, 0, lsf, 30);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_SID] == 2 && e[V3_SRES] == M17_TNC_RESULT_NONE && X.state == M17_TNC_STREAM);

    /* queue full during the stream: counted against it, never a result (v2's result_seq still moves, as before) */
    memset(&f, 0, sizeof f);
    uint8_t seq0 = X.result_seq;
    R.modem_full = true;
    for (int i = 0; i < 2; i++) { f.fn = (uint16_t)i; R.now += 40; m17kiss_stream_frame_pack(&f, fb); send(&X, 2, 0, fb, 26); }
    R.modem_full = false;
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_SID] == 2 && e[V3_SRES] == M17_TNC_RESULT_NONE && e[V3_SDROP] == 2);
    CHECK(e[13] == (uint8_t)(seq0 + 2) && e[11] == M17_TNC_REFUSE_QUEUE_FULL);
    f.fn = 2; f.eos = true; R.now += 40; m17kiss_stream_frame_pack(&f, fb); send(&X, 2, 0, fb, 26);
    CHECK(X.draining);

    /* while it drains: a packet is its own transaction, and a second LSF is refused without taking the stream's id */
    send(&X, 0, 0, (const uint8_t *)"hi", 2);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_PID] == 1 && e[V3_PRES] == M17_TNC_RESULT_PACKET_QUEUED);
    CHECK(e[V3_SID] == 2 && e[V3_SRES] == M17_TNC_RESULT_NONE);
    CHECK(e[12] == M17_TNC_RESULT_PACKET_QUEUED);      /* v2: the shared field shows the packet (the S2-B hazard) */
    send(&X, 2, 0, lsf, 30);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_SID] == 2 && e[V3_SRES] == M17_TNC_RESULT_NONE && e[11] == M17_TNC_REFUSE_STILL_ON_AIR);

    /* the drain ends: the stream's own result; then a packet refusal (inhibit) does not overwrite it */
    RS.busy = false; RS.ended_well = true;
    m17_tnc_poll(&X);
    RS.inhibit = true;
    send(&X, 0, 0, (const uint8_t *)"hi", 2);
    RS.inhibit = false;
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_SID] == 2 && e[V3_SRES] == M17_TNC_RESULT_SENT && e[V3_SDROP] == 2);
    CHECK(e[V3_PID] == 2 && e[V3_PRES] == M17_TNC_RESULT_REFUSED && e[V3_PREF] == M17_TNC_REFUSE_INHIBIT);
    CHECK(e[12] == M17_TNC_RESULT_REFUSED);            /* v2 would read the packet's refusal */

    /* an encrypted full packet: a packet refusal */
    {
        uint8_t plsf[30], body[64];
        uint8_t td[] = {0x05, 'h', 'i', 0};
        make_lsf(plsf, me, false, 0x08);
        memcpy(body, plsf, 30); memcpy(body + 30, td, 4);
        uint16_t c = m17kiss_crc16(td, 4); body[34] = (uint8_t)(c >> 8); body[35] = (uint8_t)c;
        send(&X, 1, 0, body, 36);
        e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
        CHECK(e[V3_PID] == 3 && e[V3_PRES] == M17_TNC_RESULT_REFUSED && e[V3_PREF] == M17_TNC_REFUSE_ENCRYPTED);
        CHECK(e[V3_SRES] == M17_TNC_RESULT_SENT);
    }

    /* message identity: a full packet carrying a VD message reports its type and id with the packet result (here: queued; a refusal reports it the same way);
     * the encrypted packet above was not a VD message, so it reported none */
    CHECK(X.packet_vd_type == 0 && X.packet_vd_id == 0);
    {
        uint8_t plsf[30], body[64];
        uint8_t td[] = {0x00, 0xD1, 0x01, 0x01, 0x12, 0x34, 0x02, 'h', 'i', 0, 0};
        make_lsf(plsf, me, false, 0x00);
        memcpy(body, plsf, 30); memcpy(body + 30, td, sizeof td - 2);
        uint16_t c = m17kiss_crc16(td, sizeof td - 2);
        body[30 + sizeof td - 2] = (uint8_t)(c >> 8); body[30 + sizeof td - 1] = (uint8_t)c;
        send(&X, 1, 0, body, 30 + sizeof td);
        CHECK(X.packet_vd_type == 1 && X.packet_vd_id == 0x1234 && X.packet_result == M17_TNC_RESULT_PACKET_QUEUED);
        /* packet_id is a byte and wraps through 0; 'a host packet exists' must not depend on it (reviewer finding) */
        for (int i = 0, todo = 256 - X.packet_id; i < todo; i++) send(&X, 1, 0, body, 30 + sizeof td);
        CHECK(X.packet_id == 0 && X.packet_any && X.packet_vd_id == 0x1234);
    }

    /* the next stream gets a new id and a clean drop count; aborted mid-stream -> ABORTED for that id only */
    send(&X, 2, 0, lsf, 30);
    ctl(&X, M17L_OP_ABORT, NULL, 0);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_SID] == 3 && e[V3_SRES] == M17_TNC_RESULT_ABORTED && e[V3_SDROP] == 0);
    RS.busy = false;

    /* the radio refusing begin is that stream's refusal */
    refuse_begin = 1;
    send(&X, 2, 0, lsf, 30);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_SID] == 4 && e[V3_SRES] == M17_TNC_RESULT_REFUSED && e[V3_SREF] == M17_TNC_REFUSE_RADIO);

    /* stream_id wraps (u8), and a stream ended by the radio before its EOS frame reports RADIO_ENDED */
    X.stream_id = 255;
    send(&X, 2, 0, lsf, 30);
    CHECK(X.state == M17_TNC_STREAM);
    RS.busy = false;
    m17_tnc_poll(&X);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_SID] == 0 && e[V3_SRES] == M17_TNC_RESULT_RADIO_ENDED);

    /* drops saturate at 255 */
    send(&X, 2, 0, lsf, 30);
    R.modem_full = true;
    memset(&f, 0, sizeof f);
    for (int i = 0; i < 300; i++) { f.fn = (uint16_t)(i & 0x7FFF); R.now += 1; m17kiss_stream_frame_pack(&f, fb); send(&X, 2, 0, fb, 26); }
    R.modem_full = false;
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_SDROP] == 255 && e[V3_SRES] == M17_TNC_RESULT_NONE);
    ctl(&X, M17L_OP_ABORT, NULL, 0);
    RS.busy = false;

    /* a fresh TNC (radio restart): ids back to 0, no stale results */
    m17_tnc_init(&X, &hal, &cfg);
    e = status(&X, &n) + M17_TNC_STATUS_V1_LEN;
    CHECK(e[V3_SID] == 0 && e[V3_SRES] == 0 && e[V3_PID] == 0 && e[V3_PRES] == 0 && e[V3_SDROP] == 0);
}

/* DATA ONLY (Phase 8): the largest datagram, 3836 bytes, is one type 1 (data) stream of 240 frames, 9.6 s. It must
 * reach the radio whole under the 10 s limit, as data, with its EOS frame, and not be stopped for air time. */
static void test_data_only_max(uint64_t me)
{
    m17_tnc_config_t cfg = {me, 0, ALLCAPS, 10, "fw", "prof"};
    static m17_tnc_t D;
    uint8_t lsf[30];

    memset(&R, 0, sizeof R);
    m17_tnc_init(&D, &HAL, &cfg);
    arm(&D);
    make_lsf(lsf, me, true, 0);
    lsf[13] = 0x03;                               /* stream, data type 1 (data only) */
    uint16_t c = m17kiss_crc16(lsf, 28); lsf[28] = (uint8_t)(c >> 8); lsf[29] = (uint8_t)c;
    CHECK(m17kiss_lsf_valid(lsf, 30) && m17kiss_lsf_is_stream(lsf));
    stream_burst(&D, lsf, 240);
    CHECK(R.stream_begin == 1 && R.stream_frames == 240 && R.last_eos && R.last_fn == 239);
    CHECK(R.stream_end == 1 && R.stream_aborted == 0 && D.c.max_duration_stops == 0 && D.c.underruns == 0);
    CHECK(D.state == M17_TNC_IDLE);
}

/* ---- QR_GET / QR_SET (Phase 9.5): the TNC passes the record through; the binding checks and queues ---- */
static struct { uint8_t ans[700]; size_t ans_len; uint8_t set_ret, seq; size_t set_len; int sets, gets; } Q;
static size_t q_get(void *c, const uint8_t **o) { (void)c; Q.gets++; *o = Q.ans; return Q.ans_len; }
static uint8_t q_set(void *c, const uint8_t *rec, size_t n, uint8_t *seq)
{
    (void)c; (void)rec; Q.sets++; Q.set_len = n;
    if (Q.set_ret == 0) *seq = ++Q.seq;
    return Q.set_ret;
}

static void ctl_big(m17_tnc_t *t, uint8_t op, const uint8_t *a, size_t n)
{
    static uint8_t b[M17L_CTL_HDR + 700]; size_t k = m17l_ctl_build(op, 9, a, n, b, sizeof b); send(t, 0, KISS_CMD_SETHARDWARE, b, k);
}

static void test_quick_sync(uint64_t me)
{
    m17_tnc_t X;
    m17_tnc_hal_t h = HAL;
    m17_tnc_config_t c = {me, 0, ALLCAPS | M17L_CAP_QUICK_REPLIES, 10, "t", "p"};
    uint8_t rec[610];

    /* without the hal callbacks (older bindings): unknown opcode, whatever the capability word says */
    memset(&R, 0, sizeof R);
    m17_tnc_init(&X, &h, &c);
    ctl_big(&X, M17L_OP_QR_GET, NULL, 0);
    CHECK(out_frames(F, L, 16) == 1 && F[0][6] == (M17L_OP_ERROR | 0x80) && F[0][8] == M17L_OP_QR_GET &&
          F[0][9] == M17L_ERR_UNKNOWN_OPCODE);
    /* callbacks but no capability (the profile switched it off): also unknown */
    h.quick_get = q_get; h.quick_set = q_set;
    c.capabilities = ALLCAPS;
    m17_tnc_init(&X, &h, &c);
    ctl_big(&X, M17L_OP_QR_SET, rec, 8);
    CHECK(out_frames(F, L, 16) == 1 && F[0][9] == M17L_ERR_UNKNOWN_OPCODE && Q.sets == 0);

    c.capabilities = ALLCAPS | M17L_CAP_QUICK_REPLIES;
    m17_tnc_init(&X, &h, &c);
    /* GET: the binding's answer, byte for byte, even a 608-byte record (the long store's largest) with FEND/FESC */
    memset(&Q, 0, sizeof Q);
    for (size_t i = 0; i < 612; i++) Q.ans[i] = (uint8_t)(i * 37u);
    Q.ans[5] = KISS_FEND; Q.ans[6] = KISS_FESC;
    Q.ans_len = 612;
    ctl_big(&X, M17L_OP_QR_GET, NULL, 0);
    CHECK(out_frames(F, L, 16) == 1 && F[0][6] == (M17L_OP_QR_GET | 0x80) && F[0][7] == 9);
    CHECK(L[0] == 8 + 612 && memcmp(F[0] + 8, Q.ans, 612) == 0);
    /* GET with arguments: bad length, the binding not asked */
    ctl_big(&X, M17L_OP_QR_GET, rec, 1);
    CHECK(out_frames(F, L, 16) == 1 && F[0][9] == M17L_ERR_BAD_LENGTH && Q.gets == 1);
    /* no answer from the binding: busy (never an empty success) */
    Q.ans_len = 0;
    ctl_big(&X, M17L_OP_QR_GET, NULL, 0);
    CHECK(out_frames(F, L, 16) == 1 && F[0][9] == M17L_ERR_BUSY);

    /* SET accepted: [0, seq]; the whole argument reaches the binding */
    memset(rec, 0x41, sizeof rec);
    ctl_big(&X, M17L_OP_QR_SET, rec, 606);
    CHECK(out_frames(F, L, 16) == 1 && F[0][6] == (M17L_OP_QR_SET | 0x80) && L[0] == 10);
    CHECK(F[0][8] == 0 && F[0][9] == 1 && Q.set_len == 606);
    /* SET refused by the check: [status, 0], the sequence does not move */
    Q.set_ret = 6;   /* M17L_QUICK_E_TEXT */
    ctl_big(&X, M17L_OP_QR_SET, rec, 20);
    CHECK(out_frames(F, L, 16) == 1 && F[0][8] == 6 && F[0][9] == 0 && Q.seq == 1);
    /* SET while one is pending: ERR_BUSY */
    Q.set_ret = M17_TNC_QR_BUSY;
    ctl_big(&X, M17L_OP_QR_SET, rec, 20);
    CHECK(out_frames(F, L, 16) == 1 && F[0][6] == (M17L_OP_ERROR | 0x80) && F[0][9] == M17L_ERR_BUSY);
    /* an empty SET: bad length, not passed on */
    int sets = Q.sets;
    ctl_big(&X, M17L_OP_QR_SET, NULL, 0);
    CHECK(out_frames(F, L, 16) == 1 && F[0][9] == M17L_ERR_BAD_LENGTH && Q.sets == sets);
    /* the opcode after QR_SET is still unknown */
    ctl_big(&X, 0x0A, NULL, 0);
    CHECK(out_frames(F, L, 16) == 1 && F[0][8] == 0x0A && F[0][9] == M17L_ERR_UNKNOWN_OPCODE);
    /* quick sync never arms or keys anything */
    CHECK(!X.armed && R.packets == 0 && R.stream_begin == 0);
}

/* GET_DEVICE fake: the radio supplies a record, or none */
static const uint8_t DEV_REC[4] = {1, 2, 3, 4};
static struct { int calls; size_t n; } DEV = {0, sizeof DEV_REC};
static size_t dev_status(void *c, const uint8_t **out) { (void)c; DEV.calls++; *out = DEV_REC; return DEV.n; }

int main(void)
{
    uint64_t me = enc("N0CALL");
    m17_tnc_config_t cfg = {me, 0, ALLCAPS, 10, "m17link-fw-test", "m17-voice-packet"};

    /* 1. power-up: disarmed, data refused */
    memset(&R, 0, sizeof R);
    m17_tnc_init(&T, &HAL, &cfg);
    uint8_t hello[] = "hello";
    send(&T, 0, 0, hello, 5);
    CHECK(R.packets == 0 && T.c.tx_refused == 1 && !T.armed);
    /* arm request without confirmation stays pending */
    ctl(&T, M17L_OP_TX_ARM_REQUEST, NULL, 0);
    int k = out_frames(F, L, 16);
    CHECK(k == 1 && F[0][0] == 0x06 && F[0][6] == (M17L_OP_TX_ARM_REQUEST | 0x80) && F[0][8] == 0);
    m17_tnc_poll(&T);
    CHECK(!T.armed && T.arm_pending);
    R.confirm = true; m17_tnc_poll(&T); R.confirm = false;
    CHECK(T.armed);

    /* 2. basic packet: LSF built with own callsign, RAW prefix in a separate segment */
    send(&T, 0, 0, hello, 5);
    CHECK(R.packets == 1 && R.last_nhead == 1 && R.last_head[0] == 0 && R.last_len == 5);
    CHECK(m17kiss_lsf_valid(R.last_lsf, 30) && !m17kiss_lsf_is_stream(R.last_lsf));
    uint64_t src = 0; for (int i = 6; i < 12; i++) src = (src << 8) | R.last_lsf[i];
    CHECK(src == me);

    /* 3. full packet: foreign SRC refused (no impersonation), encrypted refused, bad CRC refused */
    uint8_t lsf[30], body[64];
    uint8_t td[] = {0x05, 'h', 'i', 0};
    make_lsf(lsf, enc("OTHER"), false, 0);
    size_t n = 0; memcpy(body, lsf, 30); n = 30; memcpy(body + n, td, 4); n += 4;
    uint16_t c = m17kiss_crc16(td, 4); body[n++] = (uint8_t)(c >> 8); body[n++] = (uint8_t)c;
    send(&T, 1, 0, body, n);
    CHECK(R.packets == 1 && T.c.src_mismatch == 1);
    make_lsf(lsf, me, false, 0); memcpy(body, lsf, 30);
    send(&T, 1, 0, body, n);
    CHECK(R.packets == 2 && R.last_nhead == 0 && R.last_len == 4 && R.last_data[0] == 0x05);
    make_lsf(lsf, me, false, 0x08); memcpy(body, lsf, 30);
    send(&T, 1, 0, body, n);
    CHECK(R.packets == 2 && T.c.protocol_violations == 1);
    make_lsf(lsf, me, false, 0); memcpy(body, lsf, 30); body[n - 1] ^= 1;
    send(&T, 1, 0, body, n);
    CHECK(R.packets == 2 && T.c.protocol_violations == 2);

    /* 4. stream: an encrypted LSF is refused with the encryption reason, then LSF, frames, EOS */
    make_lsf(lsf, me, true, 0x08);
    send(&T, 2, 0, lsf, 30);
    CHECK(R.stream_begin == 0 && T.state == M17_TNC_IDLE && T.last_refusal == M17_TNC_REFUSE_ENCRYPTED);
    make_lsf(lsf, me, true, 0);
    send(&T, 2, 0, lsf, 30);
    CHECK(R.stream_begin == 1 && T.state == M17_TNC_STREAM);
    m17kiss_stream_frame_t f; memset(&f, 0, sizeof f);
    uint8_t fb[26];
    for (int i = 0; i < 5; i++) {
        R.now += 40; f.fn = (uint16_t)i; f.eos = i == 4; f.lich_cnt = (uint8_t)(i % 6); memcpy(f.lich, lsf + 5 * (i % 6), 5);
        m17kiss_stream_frame_pack(&f, fb); send(&T, 2, 0, fb, 26);
    }
    CHECK(R.stream_frames == 5 && R.last_eos && R.last_fn == 4 && R.stream_end == 1 && R.stream_aborted == 0);
    CHECK(T.state == M17_TNC_IDLE);

    /* 5. underrun -> stop + 0-byte frame */
    send(&T, 2, 0, lsf, 30);
    f.eos = false; f.fn = 0; m17kiss_stream_frame_pack(&f, fb); R.now += 40; send(&T, 2, 0, fb, 26);
    R.now += 81; m17_tnc_poll(&T);
    k = out_frames(F, L, 16);
    CHECK(T.c.underruns == 1 && R.stream_aborted == 1 && k == 1 && L[0] == 1 && F[0][0] == 0x20);

    /* 6. corrupted stream frame on the cable is not transmitted; foreign port aborts stream */
    send(&T, 2, 0, lsf, 30);
    m17kiss_stream_frame_pack(&f, fb); fb[12] ^= 1; R.now += 40; send(&T, 2, 0, fb, 26);
    CHECK(T.c.protocol_violations == 3 && T.state == M17_TNC_STREAM);
    send(&T, 0, 0, hello, 5);
    CHECK(T.state == M17_TNC_IDLE && T.c.protocol_violations == 4 && R.packets == 2);

    /* 7. max duration: 10 s limit -> stops after ~248 frames even if host keeps feeding */
    send(&T, 2, 0, lsf, 30);
    int before = R.stream_frames;
    for (int i = 0; i < 400; i++) { R.now += 40; f.fn = (uint16_t)i; m17kiss_stream_frame_pack(&f, fb); send(&T, 2, 0, fb, 26); }
    CHECK(T.c.max_duration_stops == 1 && R.stream_frames - before <= 250 && T.state == M17_TNC_IDLE);
    /* oversize packet duration refused: 10 s limit, 800 bytes ~ 1.4 s is fine; use a 1 s limit config */
    m17_tnc_t T2; m17_tnc_config_t cfg2 = cfg; cfg2.max_tx_seconds = 1;
    m17_tnc_init(&T2, &HAL, &cfg2); arm(&T2);
    static uint8_t big[800]; memset(big, 'x', sizeof big);
    int pk = R.packets; send(&T2, 0, 0, big, sizeof big);
    CHECK(R.packets == pk && T2.c.max_duration_stops == 1);

    /* 8. modem queue full -> host frame dropped and counted. The refused frames of 7 took 6 s: the host says that it is there */
    { uint8_t b[16]; size_t k = m17l_ctl_build(M17L_OP_PING, (uint8_t)(T.ctl_seq + 1), NULL, 0, b, sizeof b); send(&T, 0, KISS_CMD_SETHARDWARE, b, k); }
    send(&T, 2, 0, lsf, 30);
    R.modem_full = true; R.now += 40; send(&T, 2, 0, fb, 26); R.modem_full = false;
    CHECK(T.c.dropped_host_frames == 1);

    /* 9. disarm always works and aborts the stream */
    ctl(&T, M17L_OP_TX_DISARM, NULL, 0);
    CHECK(!T.armed && T.state == M17_TNC_IDLE);
    send(&T, 0, 0, hello, 5);
    CHECK(R.packets == pk);

    /* 10. RX-only profile: arm refused; no callsign: arm refused */
    m17_tnc_t T3; m17_tnc_config_t cfg3 = cfg; cfg3.capabilities = M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET;
    m17_tnc_init(&T3, &HAL, &cfg3); R.out_len = 0;
    ctl(&T3, M17L_OP_TX_ARM_REQUEST, NULL, 0);
    k = out_frames(F, L, 16);
    CHECK(k == 1 && F[0][6] == 0xFF && F[0][8] == M17L_OP_TX_ARM_REQUEST && F[0][9] == M17L_ERR_NOT_ALLOWED);
    R.confirm = true; m17_tnc_poll(&T3); R.confirm = false;
    CHECK(!T3.armed);
    cfg3 = cfg; cfg3.own_src = 0; m17_tnc_init(&T3, &HAL, &cfg3);
    ctl(&T3, M17L_OP_TX_ARM_REQUEST, NULL, 0); R.confirm = true; m17_tnc_poll(&T3); R.confirm = false;
    CHECK(!T3.armed);
    R.out_len = 0;

    /* 11. control: info, status, ping, polarity, unknown, foreign SetHardware ignored */
    ctl(&T, M17L_OP_GET_INFO, NULL, 0);
    ctl(&T, M17L_OP_GET_STATUS, NULL, 0);
    uint8_t pl[3] = {1, 2, 3}; ctl(&T, M17L_OP_PING, pl, 3);
    uint8_t pol[2] = {1, 0}; ctl(&T, M17L_OP_SET_POLARITY, pol, 2);
    ctl(&T, 0x55, NULL, 0);
    uint8_t mob[2] = {0xC1, 0x81}; send(&T, 0, KISS_CMD_SETHARDWARE, mob, 2);
    k = out_frames(F, L, 16);
    CHECK(k == 5);
    CHECK(F[0][6] == 0x82 && F[0][8] == 1 && strncmp((char *)F[0] + 16, "m17link-fw-test", 15) == 0);
    CHECK(F[1][6] == 0x83 && L[1] == 8 + 27);
    CHECK(F[2][6] == 0x81 && L[2] == 11 && F[2][10] == 3);
    CHECK(R.rx_inv && !R.tx_inv);
    CHECK(F[4][6] == 0xFF && F[4][9] == M17L_ERR_UNKNOWN_OPCODE);

    /* 12. RX path */
    make_lsf(lsf, enc("W1AW"), true, 0);
    m17_tnc_rx_lsf(&T, lsf);
    uint8_t lich6[6]; memcpy(lich6, lsf + 10, 5); lich6[5] = 2 << 5;
    uint8_t pay[16]; for (int i = 0; i < 16; i++) pay[i] = (uint8_t)(0xC0 + i);  /* needs escaping */
    m17_tnc_rx_stream(&T, lich6, 0x8007, pay);
    m17_tnc_rx_lost(&T);
    uint8_t raw[] = {0x00, 0xC0, 0xDB, 0x42};
    make_lsf(lsf, enc("W1AW"), false, 0);
    m17_tnc_rx_packet(&T, lsf, raw, sizeof raw);
    k = out_frames(F, L, 16);
    CHECK(k == 5);
    CHECK(F[0][0] == 0x20 && L[0] == 31);
    m17kiss_stream_frame_t g;
    CHECK(F[1][0] == 0x20 && m17kiss_stream_frame_parse(F[1] + 1, L[1] - 1, &g) && g.crc_ok && g.eos && g.fn == 7 && g.lich_cnt == 2 && memcmp(g.payload, pay, 16) == 0);
    CHECK(L[2] == 1);
    CHECK(F[3][0] == 0x10 && L[3] == 1 + 30 + 4 + 2 && m17kiss_crc16(F[3] + 31, 6) == 0);
    CHECK(F[4][0] == 0x00 && L[4] == 4 && F[4][1] == 0xC0 && F[4][2] == 0xDB);

    /* 13. status extension (CR-003..006): GET_INFO/GET_STATUS layouts, completion, refusals, zero fill */
    test_status_ext(me);

    /* 14. DATA ONLY maximum: 240 data frames in one stream */
    test_data_only_max(me);

    /* 15. reliability: drain cancel, abort and restart, refusals, queue saturation, counter wrap */
    test_reliability(me);
    test_result_ownership(me);
    test_quick_sync(me);

    printf("tnc: %d checks, %d failures; sizeof(m17_tnc_t)=%zu bytes\n", checks, fails, sizeof(m17_tnc_t));
    /* 13. GET_DEVICE (GATEWAY_SESSION_V1): cap gated, read only, exact length, answers only what the radio supplied */
    {
        m17_tnc_hal_t h = HAL;
        m17_tnc_t T4; m17_tnc_config_t c4 = cfg;
        c4.capabilities = ALLCAPS | M17L_CAP_DEVICE_STATUS;
        /* a: no callback -> unknown opcode, even with the cap bit set */
        m17_tnc_init(&T4, &h, &c4); R.out_len = 0;
        ctl(&T4, M17L_OP_GET_DEVICE, NULL, 0);
        k = out_frames(F, L, 16);
        CHECK(k == 1 && F[0][6] == 0xFF && F[0][9] == M17L_ERR_UNKNOWN_OPCODE);
        /* b: callback present but the cap bit off -> unknown opcode */
        h.device_status = dev_status;
        c4.capabilities = ALLCAPS;
        m17_tnc_init(&T4, &h, &c4); R.out_len = 0;
        ctl(&T4, M17L_OP_GET_DEVICE, NULL, 0);
        k = out_frames(F, L, 16);
        CHECK(k == 1 && F[0][6] == 0xFF && F[0][9] == M17L_ERR_UNKNOWN_OPCODE && DEV.calls == 0);
        /* c: both -> the record, unchanged, and the radio's state is untouched */
        c4.capabilities = ALLCAPS | M17L_CAP_DEVICE_STATUS;
        m17_tnc_init(&T4, &h, &c4); R.out_len = 0;
        ctl(&T4, M17L_OP_GET_DEVICE, NULL, 0);
        k = out_frames(F, L, 16);
        CHECK(k == 1 && F[0][6] == (M17L_OP_GET_DEVICE | 0x80) && L[0] == 8 + 4 && memcmp(F[0] + 8, DEV_REC, 4) == 0);
        CHECK(!T4.armed && DEV.calls == 1);
        /* d: an argument is a bad length and never reaches the radio */
        uint8_t junk = 1; ctl(&T4, M17L_OP_GET_DEVICE, &junk, 1);
        k = out_frames(F, L, 16);
        CHECK(k == 1 && F[0][6] == 0xFF && F[0][9] == M17L_ERR_BAD_LENGTH && DEV.calls == 1);
        /* e: nothing to report yet -> busy, not an invented record */
        DEV.n = 0;
        ctl(&T4, M17L_OP_GET_DEVICE, NULL, 0);
        k = out_frames(F, L, 16);
        CHECK(k == 1 && F[0][6] == 0xFF && F[0][9] == M17L_ERR_BUSY);
        /* f: the cap bit and opcode match the documented numbers */
        CHECK(M17L_OP_GET_DEVICE == 0x0A && M17L_CAP_DEVICE_STATUS == (1u << 13));
    }

    return fails ? 1 : 0;
}
