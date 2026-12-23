/* SPDX-License-Identifier: MIT */
/* Host tests for firmware/host_interface/m17link_port.c: the radio-independent half of the firmware integration.
 * SIMULATION only: the "radio" here is a fake m17l_ops_t. */
#include "m17link_port.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

static struct {
    uint32_t now, generation;
    uint64_t own; uint8_t can;
    int submits; bool refuse;
    uint64_t dst; uint8_t type; uint8_t data[900]; size_t len;
    int locks;
    int sbegins, sframes, sends, saborts; bool sfull; uint64_t sdst; uint8_t sdtype, slast[16]; bool seos;
} R;

static void lk(void *c) { (void)c; R.locks++; }
static void ul(void *c) { (void)c; R.locks--; }
static uint32_t now_ms(void *c) { (void)c; return R.now; }
static bool submit(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{ (void)c; if (R.refuse) return false; R.submits++; R.dst = dst; R.type = type; memcpy(R.data, d, n); R.len = n; return true; }
static void station(void *c, uint64_t *own, uint8_t *can, uint32_t *gen) { (void)c; *own = R.own; *can = R.can; *gen = R.generation; }
static bool sbegin(void *c, uint64_t dst, uint8_t dt) { (void)c; R.sbegins++; R.sdst = dst; R.sdtype = dt; return true; }
static bool sframe(void *c, const uint8_t p[16], bool eos)
{ (void)c; if (R.sfull) return false; R.sframes++; memcpy(R.slast, p, 16); R.seos = eos; return true; }
static void send_(void *c, bool aborted) { (void)c; R.sends++; R.saborts += aborted; }
/* the firmware binding before host streams (packets only), and with them */
static const m17l_ops_t OPS = {.lock = lk, .unlock = ul, .now_ms = now_ms, .submit_packet = submit, .station = station};
static const m17l_ops_t OPS_S = {.lock = lk, .unlock = ul, .now_ms = now_ms, .submit_packet = submit, .station = station,
                                 .stream_begin = sbegin, .stream_frame = sframe, .stream_end = send_};

static void rstatus(void *c, m17_tnc_radio_t *o) { (void)c; memset(o, 0, sizeof *o); o->valid = M17_TNC_RS_ZERO_FILL; o->zero_fill = 41; }
static const m17l_ops_t OPS_X = {.lock = lk, .unlock = ul, .now_ms = now_ms, .submit_packet = submit, .station = station,
                                 .stream_begin = sbegin, .stream_frame = sframe, .stream_end = send_,
                                 .radio_status = rstatus};

#if M17L_TX_WITHDRAW
static int withdraws; static bool waiting;
static bool take_back(void *c) { (void)c; withdraws++; bool w = waiting; waiting = false; return w; }
static const m17l_ops_t OPS_W = {.lock = lk, .unlock = ul, .now_ms = now_ms, .submit_packet = submit, .station = station,
                                 .radio_status = rstatus, .withdraw = take_back};
static uint8_t pkt;                      /* M17_TNC_PKT_* of the packet the radio took last */
static uint8_t pkt_state(void *c) { (void)c; return pkt; }
static const m17l_ops_t OPS_P = {.lock = lk, .unlock = ul, .now_ms = now_ms, .submit_packet = submit, .station = station,
                                 .stream_begin = sbegin, .stream_frame = sframe, .stream_end = send_,
                                 .radio_status = rstatus, .withdraw = take_back, .packet_state = pkt_state};
#endif

static uint64_t enc(const char *s) { uint64_t v = 0; size_t n = strlen(s);
    for (size_t i = n; i-- > 0;) { char ch = s[i]; int k = ch >= 'A' && ch <= 'Z' ? ch - 'A' + 1 : ch >= '0' && ch <= '9' ? ch - '0' + 27 : 39; v = v * 40 + (uint64_t)k; } return v; }

static m17l_port_t P;   /* static: it is the size the firmware reserves */

static void host(uint8_t port, uint8_t cmd, const uint8_t *p, size_t n)
{
    static uint8_t buf[KISS_ENCODED_MAX(1100)];
    size_t k = kiss_encode(port, cmd, p, n, buf, sizeof buf);
    /* the UART delivers in odd-sized chunks */
    for (size_t off = 0; off < k;) { size_t c = 1 + (size_t)(rand() % 37); if (c > k - off) c = k - off; m17l_port_feed(&P, buf + off, c); off += c; }
}

static void ctl(uint8_t op)
{
    uint8_t b[16]; size_t k = m17l_ctl_build(op, 7, NULL, 0, b, sizeof b); host(0, KISS_CMD_SETHARDWARE, b, k);
}

/* drain the host side through a small UART-sized buffer and decode every KISS frame */
static uint8_t F[256][KISS_MAX_FRAME]; static size_t L[256];
static int drain(void)
{
    static kiss_decoder_t d; static bool init;
    if (!init) { kiss_decoder_init(&d); init = true; }
    uint8_t buf[64]; size_t n; int k = 0;
    while ((n = m17l_port_output(&P, buf, sizeof buf)) > 0) {
        size_t off = 0;
        while (off < n) { size_t u = 0;
            if (kiss_decoder_feed(&d, buf + off, n - off, &u) == KISS_DEC_FRAME && k < 256) { memcpy(F[k], d.frame, d.frame_len); L[k++] = d.frame_len; }
            off += u; }
    }
    return k;
}

static void make_lsf(uint8_t lsf[30], uint64_t dst, uint64_t src, uint8_t can, uint8_t meta0)
{
    memset(lsf, 0, 30);
    for (int i = 0; i < 6; i++) { lsf[i] = (uint8_t)(dst >> (40 - 8 * i)); lsf[6 + i] = (uint8_t)(src >> (40 - 8 * i)); }
    uint16_t type = (uint16_t)((can & 0xF) << 7) | 0x0002;
    lsf[12] = (uint8_t)(type >> 8); lsf[13] = (uint8_t)type; lsf[14] = meta0;
    uint16_t c = m17kiss_crc16(lsf, 28); lsf[28] = (uint8_t)(c >> 8); lsf[29] = (uint8_t)c;
}

static void full_packet(const uint8_t lsf[30], const uint8_t *td, size_t n)
{
    static uint8_t b[1000]; memcpy(b, lsf, 30); memcpy(b + 30, td, n);
    uint16_t c = m17kiss_crc16(td, n); b[30 + n] = (uint8_t)(c >> 8); b[31 + n] = (uint8_t)c;
    host(1, 0, b, n + 32);
}

#if M17L_GW_META
/* F1-F3, F5 (gateway/docs/integration/FIRMWARE_HANDOFF.md, KISS_INTERFACE.md 2.4) */
static void rstatus_ch(void *c, m17_tnc_radio_t *o)
{ (void)c; memset(o, 0, sizeof *o); o->valid = M17_TNC_RS_CHANNEL | M17_TNC_RS_INHIBIT; o->channel_busy = true; o->rx_active = true; }
static int8_t rssi_fn(void *c) { (void)c; return -93; }
static const m17l_ops_t OPS_G = {.lock = lk, .unlock = ul, .now_ms = now_ms, .submit_packet = submit, .station = station,
                                 .radio_status = rstatus_ch, .rx_rssi = rssi_fn};

static void ctl_args(uint8_t op, const uint8_t *a, size_t n)
{
    uint8_t b[32]; size_t k = m17l_ctl_build(op, 9, a, n, b, sizeof b); host(0, KISS_CMD_SETHARDWARE, b, k);
}
/* F[i] = type byte, then 'M17L' version opcode seq args */
static bool is_meta(int i) { return F[i][0] == 0x06 && L[i] == 1 + 7 + 6 && F[i][6] == M17L_OP_RX_META; }
static const uint8_t *meta_args(int i) { return F[i] + 8; }

static void test_gateway_meta(void)
{
    m17_tnc_config_t cfg = {0, 0, M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_PACKET, 10, "test", "next"};
    /* backward compatibility: a binding without rx_rssi never offers the capability, whatever the profile claims */
    m17_tnc_config_t claim = cfg; claim.capabilities |= M17L_CAP_GATEWAY_META;
    m17l_port_init(&P, &OPS_X, &claim);
    CHECK(!(P.tnc.cfg.capabilities & M17L_CAP_GATEWAY_META));
    m17l_port_init(&P, &OPS_G, &cfg);
    CHECK((P.tnc.cfg.capabilities & M17L_CAP_GATEWAY_META) && (P.tnc.cfg.capabilities & M17L_CAP_STATUS_EXT));

    /* GET_INFO without a role: gw_ext_version 1 and role 0 trail the own address; RX gets no RX_META */
    R.now += 1000;
    ctl(M17L_OP_GET_INFO);
    int k = drain();
    CHECK(k == 1 && F[0][6] == (M17L_OP_GET_INFO | 0x80));
    CHECK(F[0][L[0] - 2] == M17L_GW_EXT_VERSION && F[0][L[0] - 1] == M17L_ROLE_NONE);
    CHECK(m17l_port_host_role(&P) == M17L_ROLE_NONE);
    uint8_t lsf[30], sms[] = {0x05, 'h', 'i', 0};
    make_lsf(lsf, 0xFFFFFFFFFFFFull, enc("AB1CD"), 3, 0);
    m17l_port_rx_packet(&P, lsf, sms, sizeof sms);
    k = drain();
    CHECK(k == 1 && F[0][0] == 0x10);   /* port 1 only: no unsolicited frame for a host that did not ask */

    /* F5: GET_INFO with the gateway role; the radio echoes it */
    uint8_t role = M17L_ROLE_GATEWAY;
    ctl_args(M17L_OP_GET_INFO, &role, 1);
    k = drain();
    CHECK(k == 1 && F[0][L[0] - 2] == M17L_GW_EXT_VERSION && F[0][L[0] - 1] == M17L_ROLE_GATEWAY);
    CHECK(m17l_port_host_role(&P) == M17L_ROLE_GATEWAY);

    /* ref counts every packet forwarded in this port (the SMS above was the first), so the host sees gaps */
    /* F2 + F3: a location VD (RAW packet, magic 0xD1, type 2) reaches the host on ports 1 and 0, then its RX_META */
    uint8_t vd[1 + 4 + 11 + 2] = {0x00, 0xD1, 0x02, 0x00, 0x0B, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 0xAA, 0xBB};
    m17l_port_rx_packet(&P, lsf, vd, sizeof vd);
    k = drain();
    CHECK(k == 3 && F[0][0] == 0x10 && F[1][0] == 0x00 && is_meta(2));
    CHECK(L[0] == 1 + 30 + sizeof vd + 2 && memcmp(F[0] + 31, vd, sizeof vd) == 0);
    CHECK(L[1] == 1 + sizeof vd - 1 && memcmp(F[1] + 1, vd + 1, sizeof vd - 1) == 0);
    const uint8_t *m = meta_args(2);
    CHECK(m[0] == M17L_META_PACKET && m[1] == 2 && (int8_t)m[2] == -93 && m[3] == M17L_META_QUALITY_UNKNOWN);
    CHECK(m[4] == 3 && m[5] == (M17L_META_CRC_OK | M17L_META_LOCATION_VD));
    uint8_t seq0 = F[2][7];
    /* an SMS: no location flag, next ref and sequence */
    m17l_port_rx_packet(&P, lsf, sms, sizeof sms);
    k = drain();
    CHECK(k == 2 && is_meta(1) && meta_args(1)[0] == M17L_META_PACKET && meta_args(1)[1] == 3);
    CHECK(meta_args(1)[5] == M17L_META_CRC_OK && F[1][7] == (uint8_t)(seq0 + 1));

    /* F3: a stream: start after its LSF, end after the loss frame with the quality of every frame heard */
    uint8_t slsf[30], pay[16] = {0}, chunk[5] = {1, 2, 3, 4, 5};
    make_lsf(slsf, 0xFFFFFFFFFFFFull, enc("AB1CD"), 7, 0);
    slsf[13] = (uint8_t)((slsf[13] & 0x80) | 0x05);
    { uint16_t c = m17kiss_crc16(slsf, 28); slsf[28] = (uint8_t)(c >> 8); slsf[29] = (uint8_t)c; }
    m17l_port_rx_lsf(&P, slsf);
    m17l_port_rx_stream(&P, 0, chunk, 0, pay, 0, false);
    m17l_port_rx_stream(&P, 1, chunk, 1, pay, 9, false);
    m17l_port_rx_stream(&P, 2, chunk, 2, pay, 2, true);       /* LICH failed: not forwarded, counted as 18 */
    m17l_port_rx_end(&P);
    k = drain();
    CHECK(k == 6 && L[0] == 31 && is_meta(1) && L[2] == 27 && L[3] == 27 && L[4] == 1 && is_meta(5));
    CHECK(meta_args(1)[0] == M17L_META_STREAM_START && meta_args(1)[1] == 1 && meta_args(1)[4] == 7);
    CHECK(meta_args(1)[3] == M17L_META_QUALITY_UNKNOWN && meta_args(1)[5] == M17L_META_CRC_OK);
    CHECK(meta_args(5)[0] == M17L_META_STREAM_END && meta_args(5)[1] == 1 && meta_args(5)[4] == 7);
    CHECK(meta_args(5)[3] == 50);    /* (0 + 9 + 18) / (3 x 18) = 50 % loss */
    /* a loss of signal outside a stream (after a packet) has no stream end */
    m17l_port_rx_end(&P);
    k = drain();
    CHECK(k == 1 && L[0] == 1);

    /* F1: the binding's channel activity reaches GET_STATUS, bits 2 and 3, valid 0x20 */
    ctl(M17L_OP_GET_STATUS);
    k = drain();
    CHECK(k == 1 && L[0] == 1 + 7 + M17_TNC_STATUS_V1_LEN + M17_TNC_STATUS_EXT_LEN);
    const uint8_t *e = F[0] + 1 + 7 + M17_TNC_STATUS_V1_LEN;
    CHECK((e[1] & (M17_TNC_ST_CHANNEL_BUSY | M17_TNC_ST_RX_ACTIVE)) == (M17_TNC_ST_CHANNEL_BUSY | M17_TNC_ST_RX_ACTIVE));
    CHECK(e[16] & M17_TNC_RS_CHANNEL);

    /* the role ends with the session: a new host gets no RX_META until it declares itself again */
    R.now += M17L_SESSION_MS + 100;
    m17l_port_poll(&P);
    CHECK(!m17l_port_session(&P) && m17l_port_host_role(&P) == M17L_ROLE_NONE);
    ctl(M17L_OP_GET_INFO);
    k = drain();
    CHECK(k == 1 && F[0][L[0] - 1] == M17L_ROLE_NONE);
    m17l_port_rx_packet(&P, lsf, vd, sizeof vd);
    k = drain();
    CHECK(k == 2 && !is_meta(0) && !is_meta(1));
}
#endif

#if M17L_RX_EVENT
/* RC2.3 C5 (KISS_INTERFACE.md 2.4.1): SYNTHETIC levels; ids, the measurement window, opt-in, drops and wraparound */
static struct { int8_t rssi; uint8_t basis; uint32_t at; bool ok; } SMP;
static bool sample_fn(void *c, int8_t *r, uint8_t *b, uint32_t *at) { (void)c; *r = SMP.rssi; *b = SMP.basis; *at = SMP.at; return SMP.ok; }
static const m17l_ops_t OPS_E = {.lock = lk, .unlock = ul, .now_ms = now_ms, .submit_packet = submit, .station = station,
                                 .radio_status = rstatus_ch, .rx_rssi = rssi_fn, .rx_sample = sample_fn};
static uint16_t be16(const uint8_t *b) { return (uint16_t)((b[0] << 8) | b[1]); }
static bool is_ext(int i) { return F[i][0] == 0x06 && L[i] == 1 + 7 + 18 && F[i][6] == M17L_OP_RX_META && (F[i][13] & M17L_META_EXT_ID); }

static void test_rx_event(void)
{
    m17_tnc_config_t cfg = {0, 0, M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_PACKET, 10, "test", "next"};
    uint8_t lsf[30], sms[] = {0x05, 'h', 'i', 0}, long_td[200];
    make_lsf(lsf, 0xFFFFFFFFFFFFull, enc("AB1CD"), 3, 0);
    m17_tnc_config_t claim = cfg; claim.capabilities |= M17L_CAP_RX_EVENT;
    m17l_port_init(&P, &OPS_G, &claim);
    CHECK(!(P.tnc.cfg.capabilities & M17L_CAP_RX_EVENT));                    /* no sample source: never offered */
    m17l_port_init(&P, &OPS_E, &cfg);
    CHECK(P.tnc.cfg.capabilities & M17L_CAP_RX_EVENT);
    SMP.ok = true; SMP.rssi = -88; SMP.basis = M17L_RSSI_ESTIMATED;

    /* an older host: gateway role with one argument. Its frames are the old ones, byte for byte */
    uint8_t role = M17L_ROLE_GATEWAY;
    ctl_args(M17L_OP_GET_INFO, &role, 1);
    int k = drain();
    CHECK(k == 1 && F[0][L[0] - 2] == M17L_GW_EXT_VERSION && F[0][L[0] - 1] == M17L_ROLE_GATEWAY);
    SMP.at = R.now;
    m17l_port_rx_packet(&P, lsf, sms, sizeof sms);
    k = drain();
    CHECK(k == 2 && L[0] == 1 + 30 + sizeof sms + 2 && is_meta(1) && (int8_t)meta_args(1)[2] == -93);

    /* features without a role change: the radio goes on acknowledging or not as before */
    uint8_t ask[2] = {M17L_ROLE_KEEP, M17L_HOST_F_RX_EVENT};
    ctl_args(M17L_OP_GET_INFO, ask, 2);
    k = drain();
    CHECK(k == 1 && F[0][L[0] - 2] == M17L_ROLE_GATEWAY && F[0][L[0] - 1] == M17L_HOST_F_RX_EVENT);
    uint8_t none[2] = {M17L_ROLE_NONE, M17L_HOST_F_RX_EVENT};
    ctl_args(M17L_OP_GET_INFO, none, 2); (void)drain();
    CHECK(m17l_port_host_role(&P) == M17L_ROLE_NONE);

    /* the same id on the packet and its RX_META, without the gateway role */
    R.now += 1000; SMP.at = R.now - 30;
    m17l_port_rx_packet(&P, lsf, sms, sizeof sms);
    R.now += 7; SMP.rssi = -40; SMP.at = R.now;               /* another signal before the host reads: must not leak in */
    k = drain();
    CHECK(k == 2 && L[0] == 1 + 30 + sizeof sms + 2 + M17L_EVENT_LEN && is_ext(1));
    const uint8_t *t = F[0] + 1 + 30 + sizeof sms, *m = meta_args(1);
    CHECK(t[2] == M17L_EVENT_TAG && be16(t + 3) == 2);        /* the older host's packet was event 1 */
    uint8_t id[7] = {lsf[28], lsf[29], t[0], t[1], t[2], t[3], t[4]};
    CHECK(m17kiss_crc16(id, 7) == be16(t + 5));
    CHECK((int8_t)m[2] == -88 && m[6] == M17L_META_EXT_VERSION && be16(m + 7) == 2 && be16(m + 9) == be16(t));
    CHECK(be16(m + 11) == be16(lsf + 28) && m[13] == M17L_RSSI_ESTIMATED && be16(m + 14) == 37);
    CHECK(m17kiss_crc16(m, 18) == 0);

    /* a sample from before the packet, no sample, or an unknown basis: unknown, never the last level heard */
    for (int c = 0; c < 4; c++) {
        SMP.rssi = -70; SMP.basis = c == 3 ? 9 : M17L_RSSI_ESTIMATED; SMP.ok = c != 1;
        SMP.at = c == 0 ? R.now - 56 : c == 2 ? R.now + 5 : R.now;
        m17l_port_rx_packet(&P, lsf, sms, sizeof sms);
        k = drain();
        CHECK(k == 2 && is_ext(1) && meta_args(1)[2] == M17L_META_RSSI_UNKNOWN && meta_args(1)[13] == M17L_RSSI_UNKNOWN);
        CHECK(be16(meta_args(1) + 14) == M17L_META_AGE_UNKNOWN);
    }
    SMP.basis = M17L_RSSI_ESTIMATED; SMP.ok = true; SMP.at = R.now - 55;    /* one frame: 80 ms less the 25 ms refresh */
    m17l_port_rx_packet(&P, lsf, sms, sizeof sms);
    k = drain();
    CHECK(k == 2 && (int8_t)meta_args(1)[2] == -70);

    /* a full ring drops packets, not ids: the survivors keep their own measurement */
    memset(long_td, 0x11, sizeof long_td); long_td[0] = 0x05;
    uint16_t first = (uint16_t)(P.rx_event + 1);
    uint32_t drops = P.c.ring_drops;
    for (int i = 0; i < 20; i++) { SMP.rssi = (int8_t)(-100 + i); SMP.at = R.now; m17l_port_rx_packet(&P, lsf, long_td, sizeof long_td); }
    CHECK(P.c.ring_drops > drops);
    SMP.rssi = -33; m17l_port_rx_packet(&P, lsf, sms, sizeof sms);
    uint16_t last = P.rx_event;
    CHECK(last == (uint16_t)(first + 20));
    k = drain();
    CHECK(k >= 4 && k % 2 == 0);
    bool tail_seen = false;
    for (int i = 0; i + 1 < k; i += 2) {
        uint16_t e = be16(F[i] + L[i] - 4);
        CHECK(is_ext(i + 1) && be16(meta_args(i + 1) + 7) == e);
        CHECK((int8_t)meta_args(i + 1)[2] == (e == last ? -33 : -100 + (int)(e - first)));
        tail_seen = tail_seen || e == last;
    }
    CHECK(tail_seen);

    P.rx_event = 0xFFFF;                                      /* the counter wraps */
    m17l_port_rx_packet(&P, lsf, sms, sizeof sms);
    k = drain();
    CHECK(k == 2 && be16(F[0] + L[0] - 4) == 0 && be16(meta_args(1) + 7) == 0);

    /* the longest packet, every byte of it escaped, with the id: whole on port 1 in one record. Its RAW twin on port 0 does
     * not fit behind it and is left out whole; a cut frame would reach the host as a shorter packet, as port 0 has no CRC */
    static uint8_t max_td[M17L_PACKET_MAX];
    for (int c = 0; c < 4; c++) {
        memset(max_td, c & 1 ? 0xC0 : 0x11, sizeof max_td); max_td[0] = c & 2 ? 0x00 : 0x05;
        uint32_t left_out = P.c.ring_drops;
        SMP.at = R.now;
        m17l_port_rx_packet(&P, lsf, max_td, sizeof max_td);
        m17l_port_rx_packet(&P, lsf, sms, sizeof sms);        /* what follows is not harmed */
        k = drain();
        CHECK(k == (c == 2 ? 5 : 4) && P.c.ring_drops == left_out + (c == 3));
        CHECK(F[0][0] == 0x10 && L[0] == 1 + 30 + sizeof max_td + 2 + M17L_EVENT_LEN && !memcmp(F[0] + 31, max_td, sizeof max_td));
        CHECK(be16(F[0] + L[0] - 4) == be16(meta_args(k - 3) + 7) && is_ext(k - 3));
        if (c == 2) CHECK(F[1][0] == 0x00 && L[1] == sizeof max_td && !memcmp(F[1] + 1, max_td + 1, sizeof max_td - 1));
        CHECK(L[k - 2] == 1 + 30 + sizeof sms + 2 + M17L_EVENT_LEN && is_ext(k - 1));
    }

    /* an older host takes the cable over inside the session: its GET_INFO turns the ids off */
    ctl(M17L_OP_GET_INFO); (void)drain();
    m17l_port_rx_packet(&P, lsf, sms, sizeof sms);
    k = drain();
    CHECK(k == 1 && L[0] == 1 + 30 + sizeof sms + 2);
    /* and so does the end of the session */
    ctl_args(M17L_OP_GET_INFO, ask, 2); (void)drain();
    CHECK(P.tnc.rx_event);
    R.now += M17L_SESSION_MS + 100; m17l_port_poll(&P);
    CHECK(!P.tnc.rx_event);
}
#endif

#if M17L_RX_HOLD
/* R2: a quiet host keeps its session while it receives a call, without polling; TX rights lapse as before */
static void stream_frames(int n, const uint8_t chunk[5])
{
    uint8_t pay[16] = {0};
    for (int i = 0; i < n; i++) { R.now += 40; m17l_port_rx_stream(&P, 0, chunk, (uint16_t)i, pay, 0, false); (void)drain(); m17l_port_poll(&P); }
}

static void test_session_hold(void)
{
    m17_tnc_config_t cfg = {0, 0, M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_PACKET, 10, "test", "hold"};
    uint8_t lsf[30], slsf[30], chunk[5] = {1, 2, 3, 4, 5};
    make_lsf(lsf, 0xFFFFFFFFFFFFull, enc("AB1CD"), 3, 0);
    memcpy(slsf, lsf, 30); slsf[13] = (uint8_t)((slsf[13] & 0x80) | 0x05);
    { uint16_t c = m17kiss_crc16(slsf, 28); slsf[28] = (uint8_t)(c >> 8); slsf[29] = (uint8_t)c; }

    m17l_port_init(&P, &OPS, &cfg);
    CHECK(P.tnc.cfg.capabilities & M17L_CAP_SESSION_HOLD);
    R.now = 500000;
    ctl(M17L_OP_GET_INFO); (void)drain(); m17l_port_poll(&P);
    ctl(M17L_OP_TX_ARM_REQUEST); (void)drain(); m17l_port_poll(&P); m17l_port_confirm(&P, true); m17l_port_poll(&P);
    CHECK(m17l_port_session(&P) && m17l_port_armed(&P) && !m17l_port_held(&P));

    /* a call starts 25 s after the host's last frame and lasts 20 s: the session outlives the 30 s */
    R.now += 25000;
    m17l_port_rx_lsf(&P, slsf); (void)drain();
    stream_frames(500, chunk);                       /* 20 s of frames, polled every 40 ms */
    CHECK(m17l_port_session(&P) && m17l_port_held(&P));
    CHECK(P.c.session_holds == 1);                   /* counted once per hold */
    CHECK(!m17l_port_armed(&P));                     /* TX rights lapsed at 30 s, as without the hold */
    CHECK(P.c.rx_stream == 500 && P.c.no_session_drops == 0);

    /* the call ends: the records left reach the host, then the session ends as it would have */
    m17l_port_rx_end(&P);
    R.now += 100; m17l_port_poll(&P);
    CHECK(m17l_port_session(&P));                    /* end record still in the ring */
    (void)drain();
    R.now += M17L_HOLD_DRAIN_MS + 1; m17l_port_poll(&P);
    CHECK(!m17l_port_session(&P) && !m17l_port_held(&P));
#if M17L_GW_META
    CHECK(m17l_port_host_role(&P) == M17L_ROLE_NONE);
#endif
    m17l_port_rx_lsf(&P, slsf);
    CHECK(P.c.no_session_drops == 1);

    /* a stream that stops without an end (fade): over after 1 s without a frame; ends like any held reception */
    ctl(M17L_OP_GET_INFO); (void)drain(); m17l_port_poll(&P);
    R.now += M17L_SESSION_MS - 500;
    m17l_port_rx_lsf(&P, slsf); (void)drain();
    stream_frames(50, chunk);
    CHECK(m17l_port_held(&P));
    R.now += M17L_HOLD_GAP_MS; m17l_port_poll(&P);
    CHECK(m17l_port_session(&P));                    /* a gap of up to 1 s is still the same call */
    R.now += M17L_HOLD_DRAIN_MS - M17L_HOLD_GAP_MS; m17l_port_poll(&P);
    CHECK(m17l_port_session(&P));
    R.now += 1; m17l_port_poll(&P);
    CHECK(!m17l_port_session(&P));

    /* the host speaks during a hold: an ordinary session again, its next silence counts from that frame */
    ctl(M17L_OP_GET_INFO); (void)drain(); m17l_port_poll(&P);
    R.now += M17L_SESSION_MS - 500;
    m17l_port_rx_lsf(&P, slsf); (void)drain();
    stream_frames(50, chunk);
    CHECK(m17l_port_held(&P));
    ctl(M17L_OP_GET_STATUS); (void)drain(); m17l_port_poll(&P);
    CHECK(m17l_port_session(&P) && !m17l_port_held(&P));
    m17l_port_rx_end(&P); (void)drain();
    R.now += M17L_SESSION_MS; m17l_port_poll(&P);
    CHECK(m17l_port_session(&P));
    R.now += 1; m17l_port_poll(&P);
    CHECK(!m17l_port_session(&P));

    /* never past the cap, whatever the receiver says */
    ctl(M17L_OP_GET_INFO); (void)drain(); m17l_port_poll(&P);
    uint32_t start = R.now;
    m17l_port_rx_lsf(&P, slsf); (void)drain();
    while (m17l_port_session(&P) && R.now - start < M17L_SESSION_MS + M17L_HOLD_MAX_MS + 10000) stream_frames(25, chunk);
    CHECK(!m17l_port_session(&P));
    CHECK(R.now - start > M17L_SESSION_MS + M17L_HOLD_MAX_MS && R.now - start <= M17L_SESSION_MS + M17L_HOLD_MAX_MS + 1000);

    /* a packet received just before the 30 s: held only until the host has read it, at most 2 s */
    uint8_t vd[] = {0x05, 'h', 'i', 0};
    ctl(M17L_OP_GET_INFO); (void)drain(); m17l_port_poll(&P);
    R.now += M17L_SESSION_MS - 200;
    m17l_port_rx_packet(&P, lsf, vd, sizeof vd);
    R.now += 300; m17l_port_poll(&P);
    CHECK(m17l_port_held(&P));                       /* unread: held */
    CHECK(drain() == 1);
    R.now += 40; m17l_port_poll(&P);
    CHECK(m17l_port_held(&P));                       /* read: the host may still speak within 2 s */
    ctl(M17L_OP_GET_STATUS); (void)drain(); m17l_port_poll(&P);
    CHECK(m17l_port_session(&P) && !m17l_port_held(&P));
    R.now += M17L_SESSION_MS + 1; m17l_port_poll(&P);
    CHECK(!m17l_port_session(&P));                   /* nothing pending: ends as without the hold */
    /* an unread packet with a host that never reads: the drain cap ends it */
    ctl(M17L_OP_GET_INFO); (void)drain(); m17l_port_poll(&P);
    R.now += M17L_SESSION_MS - 200;
    m17l_port_rx_packet(&P, lsf, vd, sizeof vd);
    R.now += 300; m17l_port_poll(&P);
    CHECK(m17l_port_held(&P));
    R.now += M17L_HOLD_DRAIN_MS; m17l_port_poll(&P);
    CHECK(!m17l_port_session(&P) && drain() == 0);   /* ring dropped as before */

    /* a packet stream long after the host went quiet does not revive anything: no session, no hold */
    R.now += 60000;
    m17l_port_rx_lsf(&P, slsf); m17l_port_poll(&P);
    CHECK(!m17l_port_session(&P) && !m17l_port_held(&P));
    /* a clock stamp from the receiver task newer than the poll's clock still holds */
    ctl(M17L_OP_GET_INFO); (void)drain(); m17l_port_poll(&P);
    R.now += M17L_SESSION_MS + 1;
    m17l_port_rx_lsf(&P, slsf); (void)drain();
    P.rx_seen_ms = R.now + 5;
    m17l_port_poll(&P);
    CHECK(m17l_port_held(&P));
}
#endif

#if M17L_TX_WITHDRAW
static void ctl_seq(uint8_t op, uint8_t seq)
{
    uint8_t b[16]; size_t k = m17l_ctl_build(op, seq, NULL, 0, b, sizeof b); host(0, KISS_CMD_SETHARDWARE, b, k);
}

static void yes(void)
{
    ctl_seq(M17L_OP_TX_ARM_REQUEST, (uint8_t)(P.tnc.ctl_seq + 1)); m17l_port_poll(&P); m17l_port_confirm(&P, true); m17l_port_poll(&P);
}

/* what a host handed over goes with its permission, and the permission goes with the program */
static void test_withdraw(void)
{
    m17_tnc_config_t cfg = { 0, 0, M17L_CAP_TX_PACKET, 10, "t", "t" };
    memset(&R, 0, sizeof R); R.own = enc("N0AAA"); R.generation = 1; R.now = 1000;
    m17l_port_init(&P, &OPS_W, &cfg);
    ctl_seq(M17L_OP_GET_INFO, 1); yes();
    CHECK(m17l_port_armed(&P));
    uint8_t lsf[30];
    static const uint8_t sms[] = {0x05, 'h', 'i', 0};
    make_lsf(lsf, enc("N0BBB"), R.own, 0, 0);
    full_packet(lsf, sms, sizeof sms);
    CHECK(R.submits == 1 && P.tnc.packet_result == M17_TNC_RESULT_PACKET_QUEUED);
    uint8_t id = P.tnc.packet_id;
    /* ABORT: the packet's own result changes, the permission stays */
    waiting = true; withdraws = 0; ctl_seq(M17L_OP_ABORT, 3);
    CHECK(withdraws == 1 && P.tnc.packet_result == M17_TNC_RESULT_ABORTED && P.tnc.packet_id == id && m17l_port_armed(&P));
    /* nothing there any more: the result of what was sent stays */
    full_packet(lsf, sms, sizeof sms);
    ctl_seq(M17L_OP_ABORT, 4);
    CHECK(withdraws == 2 && P.tnc.packet_result == M17_TNC_RESULT_PACKET_QUEUED);
    /* the same program: in sequence, also over the wrap and with requests lost */
    ctl_seq(M17L_OP_GET_INFO, 5); ctl_seq(M17L_OP_GET_STATUS, 13);
    CHECK(m17l_port_armed(&P));
    ctl_seq(M17L_OP_PING, 15); ctl_seq(M17L_OP_PING, 16); P.tnc.ctl_seq = 253; ctl_seq(M17L_OP_PING, 254); ctl_seq(M17L_OP_GET_STATUS, 1);
    CHECK(m17l_port_armed(&P));
    /* another one: from its beginning, the same number again, or a jump. It has to ask, and a question of the first is gone */
    static const uint8_t from[] = {40, 1, 200}, to[] = {1, 1, 220};
    for (int i = 0; i < 3; i++) {
        ctl_seq(M17L_OP_PING, (uint8_t)(from[i] - 1)); yes();
        CHECK(m17l_port_armed(&P));
        waiting = true;
        ctl_seq(M17L_OP_GET_INFO, to[i]);
        CHECK(!m17l_port_armed(&P) && !waiting);
    }
    ctl_seq(M17L_OP_TX_ARM_REQUEST, 221); m17l_port_poll(&P);
    CHECK(m17l_port_confirm_pending(&P));
    ctl_seq(M17L_OP_GET_INFO, 1); m17l_port_poll(&P); m17l_port_confirm(&P, true); m17l_port_poll(&P);
    CHECK(!m17l_port_confirm_pending(&P) && !m17l_port_armed(&P));
    /* more requests at once than the answers' buffer holds: what fits is whole, and the next one is answered (FW-03) */
    (void)drain();
    for (int i = 0; i < 90; i++) ctl_seq(M17L_OP_GET_INFO, (uint8_t)(i + 2));
    int answered = drain();
    CHECK(answered > 0 && answered < 90);
    for (int i = 0; i < answered; i++) CHECK(L[i] == L[0]);
    ctl_seq(M17L_OP_PING, 92);
    CHECK(drain() == 1);
    /* the session's end */
    yes(); waiting = true; R.now += 31000; m17l_port_poll(&P);
    CHECK(!m17l_port_armed(&P) && !waiting);
}

static uint8_t next_seq(void) { return (uint8_t)(P.tnc.ctl_seq + 1); }

/* a packet's end, as the radio tells it (INT-03) */
static void test_packet_state(void)
{
    static const struct { uint8_t states[3], bursts, refused, result, refusal; } CASES[] = {
        {{M17_TNC_PKT_WAITS, M17_TNC_PKT_ON_AIR, M17_TNC_PKT_SENT}, 1, 0, M17_TNC_RESULT_SENT, M17_TNC_REFUSE_NONE},
        {{M17_TNC_PKT_WAITS, M17_TNC_PKT_SENT, M17_TNC_PKT_SENT}, 1, 0, M17_TNC_RESULT_SENT, M17_TNC_REFUSE_NONE},
        {{M17_TNC_PKT_WAITS, M17_TNC_PKT_ON_AIR, M17_TNC_PKT_CUT}, 1, 0, M17_TNC_RESULT_RADIO_ENDED, M17_TNC_REFUSE_NONE},
        {{M17_TNC_PKT_WAITS, M17_TNC_PKT_WAITS, M17_TNC_PKT_BUSY}, 0, 1, M17_TNC_RESULT_REFUSED, M17_TNC_REFUSE_BUSY_CHANNEL},
        {{M17_TNC_PKT_WAITS, M17_TNC_PKT_WAITS, M17_TNC_PKT_REFUSED}, 0, 1, M17_TNC_RESULT_REFUSED, M17_TNC_REFUSE_RADIO},
        {{M17_TNC_PKT_WAITS, M17_TNC_PKT_WAITS, M17_TNC_PKT_WAITS}, 0, 0, M17_TNC_RESULT_PACKET_QUEUED, M17_TNC_REFUSE_NONE},
    };
    m17_tnc_config_t cfg = { 0, 0, M17L_CAP_TX_PACKET, 10, "t", "t" };
    uint8_t lsf[30];
    static const uint8_t sms[] = {0x05, 'h', 'i', 0};
    make_lsf(lsf, enc("N0BBB"), R.own, 0, 0);
    for (size_t i = 0; i < sizeof CASES / sizeof *CASES; i++) {
        m17l_port_init(&P, &OPS_P, &cfg);
        ctl_seq(M17L_OP_GET_INFO, 1); yes();
        pkt = M17_TNC_PKT_WAITS;
        full_packet(lsf, sms, sizeof sms);
        CHECK(P.tnc.c.tx_bursts == 0 && P.tnc.packet_result == M17_TNC_RESULT_PACKET_QUEUED);
        uint8_t id = P.tnc.packet_id;
        for (int k = 0; k < 3; k++) { pkt = CASES[i].states[k]; m17l_port_poll(&P); m17l_port_poll(&P); }
        CHECK(P.tnc.c.tx_bursts == CASES[i].bursts && P.tnc.c.tx_refused == CASES[i].refused && P.tnc.packet_id == id);
        CHECK(P.tnc.packet_result == CASES[i].result && P.tnc.packet_refusal == CASES[i].refusal);
    }
    /* taken back while it waits: aborted, and never counted as sent */
    m17l_port_init(&P, &OPS_P, &cfg);
    ctl_seq(M17L_OP_GET_INFO, 1); yes();
    pkt = M17_TNC_PKT_WAITS; full_packet(lsf, sms, sizeof sms);
    waiting = true; ctl_seq(M17L_OP_ABORT, next_seq());
    pkt = M17_TNC_PKT_REFUSED; m17l_port_poll(&P);
    CHECK(P.tnc.packet_result == M17_TNC_RESULT_ABORTED && P.tnc.c.tx_bursts == 0 && P.tnc.c.tx_refused == 1);
}

/* a permission belongs to a program that keeps giving signs of life (FW-09) */
static void test_presence(void)
{
    m17_tnc_config_t cfg = { 0, 0, M17L_CAP_TX_PACKET | M17L_CAP_TX_STREAM, 10, "t", "t" };
    uint8_t lsf[30], sl[30];
    static const uint8_t sms[] = {0x05, 'h', 'i', 0};
    make_lsf(lsf, enc("N0BBB"), R.own, 0, 0);
    make_lsf(sl, 0xFFFFFFFFFFFFull, R.own, 0, 0); sl[13] = (uint8_t)((sl[13] & 0x80) | 0x03);
    { uint16_t c = m17kiss_crc16(sl, 28); sl[28] = (uint8_t)(c >> 8); sl[29] = (uint8_t)c; }
    /* after ms of silence, a request `step` further (0: none), then a packet: does the radio take it? */
    static const struct { uint32_t ms; uint8_t step, op; bool sent, armed; } CASES[] = {
        {M17_TNC_ASKED_MS, 0, 0, true, true}, {M17_TNC_ASKED_MS + 1, 0, 0, false, true}, {25000, 1, M17L_OP_GET_STATUS, true, true},
        /* requests were lost: allowed, and no proof */
        {M17_TNC_QUIET_MS, 8, M17L_OP_GET_STATUS, false, true}, {M17_TNC_QUIET_MS, 9, M17L_OP_GET_STATUS, false, false},
        {M17_TNC_QUIET_MS + 1, 2, M17L_OP_GET_STATUS, false, false}, {M17_TNC_QUIET_MS + 1, 255, M17L_OP_PING, false, false},
        /* a program that starts */
        {1000, 3, M17L_OP_GET_INFO, false, false}, {1000, 1, M17L_OP_GET_INFO, true, true},
    };
    for (size_t i = 0; i < sizeof CASES / sizeof *CASES; i++) {
        m17l_port_init(&P, &OPS_W, &cfg);
        ctl_seq(M17L_OP_GET_INFO, 1); yes();
        R.now += CASES[i].ms; m17l_port_poll(&P);
        if (CASES[i].step) ctl_seq(CASES[i].op, (uint8_t)(P.tnc.ctl_seq + CASES[i].step));
        int n = R.submits;
        full_packet(lsf, sms, sizeof sms);
        CHECK(R.submits - n == CASES[i].sent && m17l_port_armed(&P) == CASES[i].armed);
        CHECK(CASES[i].sent || P.tnc.packet_refusal == (CASES[i].armed ? M17_TNC_REFUSE_NOT_ASKED : M17_TNC_REFUSE_NOT_ARMED));
    }
    /* a long stream is a sign of life itself; the silence after it is not */
    m17l_port_init(&P, &OPS_P, &cfg);
    ctl_seq(M17L_OP_GET_INFO, 1); yes();
    host(2, 0, sl, 30);
    for (int i = 0; i < 200; i++) {
        m17kiss_stream_frame_t f; memset(&f, 0, sizeof f); f.fn = (uint16_t)i; f.eos = i == 199; uint8_t b[M17KISS_STREAM_FRAME_LEN];
        m17kiss_stream_frame_pack(&f, b); R.now += 40; host(2, 0, b, sizeof b); m17l_port_poll(&P);
    }
    CHECK(P.tnc.state == M17_TNC_IDLE);
    host(2, 0, sl, 30);
    CHECK(P.tnc.state == M17_TNC_STREAM);
    R.now += M17_TNC_QUIET_MS + 1; m17l_port_poll(&P);
    CHECK(P.tnc.state == M17_TNC_IDLE);
    host(2, 0, sl, 30);
    CHECK(P.tnc.state == M17_TNC_IDLE && P.tnc.stream_refusal == M17_TNC_REFUSE_NOT_ASKED);
}
#endif

int main(void)
{
    srand(1);
    memset(&R, 0, sizeof R);
    R.own = enc("N0CALL"); R.can = 3; R.generation = 1;
    m17_tnc_config_t cfg = {0, 0, M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_PACKET | M17L_CAP_TX_STREAM, 10,
                            "test", "daily"};
    m17l_port_init(&P, &OPS, &cfg);
    CHECK(P.tnc.cfg.own_src == R.own && P.tnc.cfg.can == 3);
    CHECK(!(P.tnc.cfg.capabilities & M17L_CAP_TX_STREAM));   /* not offered without stream ops */

    /* 1. no host session: decoded traffic is not queued, nothing goes out */
    uint8_t lsf[30], pay[16] = {0}, chunk[5] = {1, 2, 3, 4, 5};
    make_lsf(lsf, 0xFFFFFFFFFFFFull, enc("AB1CD"), 3, 0);
    uint8_t slsf[30];   /* a voice stream's LSF: TYPE stream bit and data type 2 */
    memcpy(slsf, lsf, 30); slsf[13] = (uint8_t)((slsf[13] & 0x80) | 0x05);
    { uint16_t c = m17kiss_crc16(slsf, 28); slsf[28] = (uint8_t)(c >> 8); slsf[29] = (uint8_t)c; }
    m17l_port_rx_lsf(&P, slsf);
    CHECK(P.c.no_session_drops == 1 && drain() == 0);

    /* 2. host opens a session with GET_INFO: reply, capabilities exclude TX_STREAM */
    ctl(M17L_OP_GET_INFO);
    int k = drain();
    CHECK(k == 1 && F[0][0] == 0x06 && F[0][6] == (M17L_OP_GET_INFO | 0x80));
    CHECK(m17l_port_session(&P) && R.locks == 0);

    /* 3. RX: LSF, trusted and untrusted stream frames, packet, end of call */
    m17l_port_rx_lsf(&P, slsf);
    m17l_port_rx_stream(&P, 2, chunk, 7, pay, 3, false);
    m17l_port_rx_stream(&P, 3, chunk, 8, pay, 40, false);      /* too many corrections */
    m17l_port_rx_stream(&P, 4, chunk, 9, pay, 2, true);        /* LICH failed */
    m17l_port_rx_stream(&P, 4, chunk, 0x800A, pay, 0, false);  /* end of stream */
    uint8_t td[] = {0x05, 'h', 'i', 0};
    m17l_port_rx_packet(&P, lsf, td, sizeof td);
    m17l_port_rx_end(&P);
    CHECK(P.c.untrusted_drops == 2);
    k = drain();
    if (k != 5) printf("k=%d lsf=%u st=%u pk=%u end=%u drops=%u head=%u tail=%u\n", k, P.c.rx_lsf, P.c.rx_stream, P.c.rx_packets, P.c.rx_end, P.c.ring_drops, P.head, P.tail);
    CHECK(k == 5);
    CHECK(k > 0 && F[0][0] == 0x20 && L[0] == 31 && memcmp(F[0] + 1, slsf, 30) == 0);   /* port 2 LSF */
    m17kiss_stream_frame_t sf;
    CHECK(k > 1 && F[1][0] == 0x20 && m17kiss_stream_frame_parse(F[1] + 1, L[1] - 1, &sf) && sf.fn == 7 &&
          sf.lich_cnt == 2 && !sf.eos);
    CHECK(k > 2 && m17kiss_stream_frame_parse(F[2] + 1, L[2] - 1, &sf) && sf.eos && sf.fn == 10);
    CHECK(k > 3 && F[3][0] == 0x10 && L[3] == 1 + 30 + 4 + 2 && m17kiss_crc16(F[3] + 31, 6) == 0);   /* port 1 */
    CHECK(k > 4 && F[4][0] == 0x20 && L[4] == 1);                                                     /* loss */

    /* 4. queue saturation: the radio outruns the host; drops are counted, every frame that goes out is whole */
    static uint8_t big[823]; for (size_t i = 0; i < sizeof big; i++) big[i] = (uint8_t)(0xC0 + (i & 1)); /* all escaped */
    big[0] = 0x07;   /* not RAW: one frame per packet (RAW is mirrored to port 0 as well) */
    for (int i = 0; i < 10; i++) m17l_port_rx_packet(&P, lsf, big, sizeof big);
    CHECK(P.c.ring_drops >= 8);
    k = drain();
    CHECK(k == (int)(10 - P.c.ring_drops));
    for (int i = 0; i < k; i++) CHECK(L[i] == 1 + 30 + 823 + 2 && memcmp(F[i] + 31, big, 823) == 0);

    /* 5. ring wrap-around with mixed record sizes: 20000 random records, interleaved draining. Every data frame
     * that comes out is intact (stream frames parse, packet CRCs hold), and sent == delivered + dropped exactly. */
    uint32_t sent = 0, got = 0, bad = 0, drops0 = P.c.ring_drops;
    for (int it = 0; it < 20000; it++) {
        int r = rand() % 4;
        if (r == 0) { m17l_port_rx_stream(&P, (uint8_t)(it % 6), chunk, (uint16_t)(it & 0x7FFF), pay, 0, false); sent++; }
        else if (r == 1) { size_t n = 1 + (size_t)(rand() % 822); big[0] = (uint8_t)(1 + it % 200); m17l_port_rx_packet(&P, lsf, big, n); sent++; }
        else if (r == 2) { m17l_port_rx_lsf(&P, slsf); sent++; }
        if (r == 3 || it % 500 == 0) {
            if (it % 500 == 0) ctl(M17L_OP_PING);   /* keeps the session open */
            int n = drain();
            for (int i = 0; i < n; i++) {
                if (F[i][0] == 0x06) continue;     /* control reply */
                got++;
                if (F[i][0] == 0x10) bad += m17kiss_crc16(F[i] + 31, L[i] - 31) != 0;
                else if (F[i][0] == 0x20 && L[i] == 27) bad += !m17kiss_stream_frame_parse(F[i] + 1, 26, &sf);
                else if (!(F[i][0] == 0x20 && L[i] == 31)) bad++;
            }
        }
    }
    { int n = drain(); for (int i = 0; i < n; i++) got += F[i][0] != 0x06; }
    CHECK(bad == 0);
    CHECK(got + (P.c.ring_drops - drops0) == sent);
    CHECK(P.head == P.tail);

    /* 6. TX before arming: refused by the TNC, nothing reaches the radio */
    uint8_t hello[] = "hello";
    host(0, 0, hello, 5);
    CHECK(R.submits == 0);
    /* arming needs the operator: pending until confirmed on the radio */
    ctl(M17L_OP_TX_ARM_REQUEST); (void)drain();
    m17l_port_poll(&P);
    CHECK(m17l_port_confirm_pending(&P) && !m17l_port_armed(&P));
    m17l_port_confirm(&P, false);                       /* operator says no */
    m17l_port_poll(&P);
    CHECK(!m17l_port_armed(&P) && !m17l_port_confirm_pending(&P));
    ctl(M17L_OP_TX_ARM_REQUEST); (void)drain(); m17l_port_poll(&P);
    m17l_port_confirm(&P, true); m17l_port_poll(&P);
    CHECK(m17l_port_armed(&P));

    /* 7. port 0: RAW type, broadcast, channel CAN */
    host(0, 0, hello, 5);
    CHECK(R.submits == 1 && R.type == 0x00 && R.len == 5 && memcmp(R.data, hello, 5) == 0 && R.dst == 0xFFFFFFFFFFFFull);
    /* port 1: binary payload with its own type, to a station */
    uint8_t bin[300]; for (int i = 0; i < 300; i++) bin[i] = (uint8_t)i; bin[0] = 0x07;
    make_lsf(lsf, enc("AB1CD"), R.own, 3, 0);
    full_packet(lsf, bin, sizeof bin);
    CHECK(R.submits == 2 && R.type == 0x07 && R.len == 299 && R.dst == enc("AB1CD") && memcmp(R.data, bin + 1, 299) == 0);
    /* refused: CAN differs from the channel's, META not zero, foreign SRC, reserved DST */
    make_lsf(lsf, enc("AB1CD"), R.own, 5, 0); full_packet(lsf, bin, 10);
    make_lsf(lsf, enc("AB1CD"), R.own, 3, 1); full_packet(lsf, bin, 10);
    make_lsf(lsf, enc("AB1CD"), enc("OTHER"), 3, 0); full_packet(lsf, bin, 10);
    make_lsf(lsf, 0xEE6B28000001ull, R.own, 3, 0); full_packet(lsf, bin, 10);
    CHECK(R.submits == 2 && P.c.tx_rejected_lsf == 3 && P.tnc.c.src_mismatch == 1);
    /* the radio refusing (busy, wrong mode) is counted, not retried */
    R.refuse = true; host(0, 0, hello, 5); R.refuse = false;
    CHECK(P.c.tx_refused_radio == 1 && R.submits == 2);
    /* stream from the host: refused (no capability in this firmware) */
    make_lsf(lsf, 0xFFFFFFFFFFFFull, R.own, 3, 0); lsf[13] |= 0x01; { uint16_t c = m17kiss_crc16(lsf, 28); lsf[28] = (uint8_t)(c >> 8); lsf[29] = (uint8_t)c; }
    host(2, 0, lsf, 30);
    CHECK(P.tnc.state == M17_TNC_IDLE && R.submits == 2);

    /* 8. channel change disarms */
    R.generation = 2; m17l_port_poll(&P);
    CHECK(!m17l_port_armed(&P));
    host(0, 0, hello, 5);
    CHECK(R.submits == 2);
    /* callsign change disarms too */
    ctl(M17L_OP_TX_ARM_REQUEST); (void)drain(); m17l_port_poll(&P); m17l_port_confirm(&P, true); m17l_port_poll(&P);
    CHECK(m17l_port_armed(&P));
    R.own = enc("N0CALL-2"); m17l_port_poll(&P);
    CHECK(!m17l_port_armed(&P));
    /* no callsign: arming refused */
    R.own = 0; m17l_port_poll(&P);
    ctl(M17L_OP_TX_ARM_REQUEST); (void)drain(); m17l_port_poll(&P);
    CHECK(!m17l_port_confirm_pending(&P) && !m17l_port_armed(&P));
    R.own = enc("N0CALL"); m17l_port_poll(&P);

    /* 9. host silent for 30 s: session closes, queue dropped, TX rights dropped */
    ctl(M17L_OP_TX_ARM_REQUEST); (void)drain(); m17l_port_poll(&P); m17l_port_confirm(&P, true); m17l_port_poll(&P);
    CHECK(m17l_port_armed(&P));
    m17l_port_rx_lsf(&P, lsf);
    R.now += M17L_SESSION_MS + 1; m17l_port_poll(&P);
    CHECK(!m17l_port_session(&P) && !m17l_port_armed(&P) && drain() == 0);

    /* 10. RX-only profile: the host can never arm */
    m17_tnc_config_t ro = cfg; ro.capabilities = M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET;
    m17l_port_init(&P, &OPS, &ro);
    ctl(M17L_OP_TX_ARM_REQUEST); k = drain();
    m17l_port_poll(&P); m17l_port_confirm(&P, true); m17l_port_poll(&P);
    CHECK(!m17l_port_armed(&P) && k == 1 && F[0][6] == (M17L_OP_ERROR | 0x80));
    host(0, 0, hello, 5);
    CHECK(R.submits == 2);

    /* 11. host streams (ops with stream support): offered, gated, validated, paced, bounded */
    R.own = enc("N0CALL"); R.can = 3; R.generation = 5; R.now = 100000;
    m17l_port_init(&P, &OPS_S, &cfg);
    CHECK(P.tnc.cfg.capabilities & M17L_CAP_TX_STREAM);
    uint8_t dl[30];
    /* data stream (type 1), broadcast */
    make_lsf(dl, 0xFFFFFFFFFFFFull, R.own, 3, 0);
    dl[13] = (uint8_t)((dl[13] & 0x80) | 0x03);
    { uint16_t c = m17kiss_crc16(dl, 28); dl[28] = (uint8_t)(c >> 8); dl[29] = (uint8_t)c; }
    host(2, 0, dl, 30);                                      /* not armed: refused */
    CHECK(R.sbegins == 0 && P.tnc.state == M17_TNC_IDLE);
    ctl(M17L_OP_TX_ARM_REQUEST); (void)drain(); m17l_port_poll(&P); m17l_port_confirm(&P, true); m17l_port_poll(&P);
    CHECK(m17l_port_armed(&P));
    host(2, 0, dl, 30);
    CHECK(R.sbegins == 1 && R.sdtype == 1 && R.sdst == 0xFFFFFFFFFFFFull && P.tnc.state == M17_TNC_STREAM);
    for (int i = 0; i < 5; i++) {
        m17kiss_stream_frame_t f; memset(&f, 0, sizeof f); f.fn = (uint16_t)(i | (i == 4 ? 0x8000 : 0)); f.eos = i == 4;
        for (int k2 = 0; k2 < 16; k2++) f.payload[k2] = (uint8_t)(16 * i + k2);
        uint8_t b[M17KISS_STREAM_FRAME_LEN]; m17kiss_stream_frame_pack(&f, b);
        R.now += 40; host(2, 0, b, sizeof b); m17l_port_poll(&P);
    }
    CHECK(R.sframes == 5 && R.seos && R.slast[0] == 64 && R.sends == 1 && R.saborts == 0 && P.tnc.state == M17_TNC_IDLE);
    CHECK(P.c.tx_streams == 1 && P.c.tx_stream_frames == 5 && P.c.tx_stream_aborts == 0);
    /* voice+data (type 3) to a station; the host stops sending: the 80 ms underrun watchdog aborts */
    make_lsf(dl, enc("AB1CD"), R.own, 3, 0);
    dl[13] = (uint8_t)((dl[13] & 0x80) | 0x07);
    { uint16_t c = m17kiss_crc16(dl, 28); dl[28] = (uint8_t)(c >> 8); dl[29] = (uint8_t)c; }
    host(2, 0, dl, 30);
    CHECK(R.sbegins == 2 && R.sdtype == 3 && R.sdst == enc("AB1CD"));
    R.now += 100; m17l_port_poll(&P);
    CHECK(R.sends == 2 && R.saborts == 1 && P.tnc.state == M17_TNC_IDLE && P.tnc.c.underruns >= 1);
    /* refused LSFs: encrypted, CAN of another channel, META set, data type 0, signed */
    int before = R.sbegins; uint32_t rej = P.c.tx_rejected_lsf;
    const uint16_t bad_types[] = {0x0003 | 0x0008 | (3u << 7), 0x0003 | (5u << 7), 0x0001 | (3u << 7),
                                  0x0003 | 0x0800 | (3u << 7)};
    for (unsigned i = 0; i < 4; i++) {
        make_lsf(dl, enc("AB1CD"), R.own, 3, 0);
        dl[12] = (uint8_t)(bad_types[i] >> 8); dl[13] = (uint8_t)bad_types[i];
        uint16_t c = m17kiss_crc16(dl, 28); dl[28] = (uint8_t)(c >> 8); dl[29] = (uint8_t)c;
        host(2, 0, dl, 30);
    }
    make_lsf(dl, enc("AB1CD"), R.own, 3, 7); dl[13] = (uint8_t)((dl[13] & 0x80) | 0x03);
    { uint16_t c = m17kiss_crc16(dl, 28); dl[28] = (uint8_t)(c >> 8); dl[29] = (uint8_t)c; }
    host(2, 0, dl, 30);
    CHECK(R.sbegins == before && P.tnc.state == M17_TNC_IDLE);
    CHECK(P.c.tx_rejected_lsf + P.tnc.c.protocol_violations + P.tnc.c.tx_refused >= rej + 5);
    /* the radio's queue full: frames dropped and counted, never blocking */
    make_lsf(dl, 0xFFFFFFFFFFFFull, R.own, 3, 0); dl[13] = (uint8_t)((dl[13] & 0x80) | 0x03);
    { uint16_t c = m17kiss_crc16(dl, 28); dl[28] = (uint8_t)(c >> 8); dl[29] = (uint8_t)c; }
    host(2, 0, dl, 30);
    R.sfull = true;
    { m17kiss_stream_frame_t f; memset(&f, 0, sizeof f); uint8_t b[M17KISS_STREAM_FRAME_LEN];
      m17kiss_stream_frame_pack(&f, b); R.now += 40; host(2, 0, b, sizeof b); }
    CHECK(P.tnc.c.dropped_host_frames == 1);
    R.sfull = false;
    /* the maximum TX duration (10 s here) ends a long stream */
    int ends = R.sends;
    for (int i = 0; i < 300 && P.tnc.state == M17_TNC_STREAM; i++) {
        m17kiss_stream_frame_t f; memset(&f, 0, sizeof f); f.fn = (uint16_t)i; uint8_t b[M17KISS_STREAM_FRAME_LEN];
        m17kiss_stream_frame_pack(&f, b); R.now += 40; host(2, 0, b, sizeof b); m17l_port_poll(&P);
    }
    CHECK(P.tnc.state == M17_TNC_IDLE && R.sends == ends + 1 && P.tnc.c.max_duration_stops == 1 && R.sframes <= 5 + 250);
    /* disarm in the middle of a stream aborts it */
    host(2, 0, dl, 30);
    CHECK(P.tnc.state == M17_TNC_STREAM);
    ends = R.sends; m17l_port_disarm(&P);
    CHECK(P.tnc.state == M17_TNC_IDLE && R.sends == ends + 1 && !m17l_port_armed(&P));
    /* RX-only build with stream ops: still never offered, never armed */
    m17l_port_init(&P, &OPS_S, &ro);
    CHECK(!(P.tnc.cfg.capabilities & M17L_CAP_TX_STREAM));

    /* CR-003..006: the binding's radio status turns the extension on, and reaches the TNC as it is */
    m17_tnc_radio_t rs_got;
    CHECK(!(P.tnc.cfg.capabilities & M17L_CAP_STATUS_EXT) && P.tnc.hal.radio_status == NULL);
    ro.capabilities |= M17L_CAP_STATUS_EXT;       /* a profile cannot claim it without the binding */
    m17l_port_init(&P, &OPS_S, &ro);
    CHECK(!(P.tnc.cfg.capabilities & M17L_CAP_STATUS_EXT));
    m17l_port_init(&P, &OPS_X, &cfg);
    CHECK((P.tnc.cfg.capabilities & M17L_CAP_STATUS_EXT) && P.tnc.hal.radio_status != NULL);
    P.tnc.hal.radio_status(P.tnc.hal.ctx, &rs_got);
    CHECK(rs_got.valid == M17_TNC_RS_ZERO_FILL && rs_got.zero_fill == 41);

#if M17L_TX_WITHDRAW
    test_withdraw();
    test_packet_state();
    test_presence();
#endif
#if M17L_GW_META
    test_gateway_meta();
#endif
#if M17L_RX_EVENT
    test_rx_event();
#endif
#if M17L_RX_HOLD
    test_session_hold();
#else
    CHECK(!(P.tnc.cfg.capabilities & M17L_CAP_SESSION_HOLD));
#endif
#if defined(M17L_RELIABLE) && M17L_RELIABLE
    CHECK(P.tnc.cfg.capabilities & M17L_CAP_RELIABLE);
#else
    CHECK(!(P.tnc.cfg.capabilities & M17L_CAP_RELIABLE));
#endif
    printf("m17link_port: %d checks, %d failures; sizeof(m17l_port_t)=%zu bytes\n", checks, fails, sizeof(m17l_port_t));
    return fails != 0;
}
