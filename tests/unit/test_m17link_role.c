/* SPDX-License-Identifier: MIT */
/* Host tests for firmware/host_interface/m17link_role.c (device roles) over the real port and TNC.
 * SIMULATION only: the "radio" here is a fake m17l_ops_t. */
#include "m17link_port.h"
#include "m17link_role.h"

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

static void ctl_arg(uint8_t op, uint8_t arg)
{
    uint8_t b[16]; size_t k = m17l_ctl_build(op, 8, &arg, 1, b, sizeof b); host(0, KISS_CMD_SETHARDWARE, b, k);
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

static m17l_role_radio_t RAD;
static void rstatus_r(void *c, m17_tnc_radio_t *o)
{
    (void)c; memset(o, 0, sizeof *o);
    o->valid = M17_TNC_RS_INHIBIT | M17_TNC_RS_CHANNEL;
    o->inhibit = RAD.tx_inhibit; o->channel_busy = RAD.channel_busy; o->rx_active = RAD.rx_active;
}
#if M17L_GW_META
static int8_t rssi(void *c) { (void)c; return -100; }
#endif
static const m17l_ops_t OPS_R = {.lock = lk, .unlock = ul, .now_ms = now_ms, .submit_packet = submit, .station = station,
                                 .stream_begin = sbegin, .stream_frame = sframe, .stream_end = send_, .radio_status = rstatus_r
#if M17L_GW_META
                                 , .rx_rssi = rssi
#endif
};

static m17l_role_t ROLE;
static void arm(void)
{
    ctl(M17L_OP_TX_ARM_REQUEST); (void)drain(); m17l_port_poll(&P);
}
static void arm_yes(void) { arm(); m17l_port_confirm(&P, true); m17l_port_poll(&P); }
static m17l_gwstat_t status(void)
{
    m17l_gwstat_t s;
    m17l_role_radio_t r = RAD;
    r.valid = M17_TNC_RS_INHIBIT | M17_TNC_RS_CHANNEL;
    m17l_role_status(&ROLE, &P, &r, R.now, &s);
    return s;
}

int main(void)
{
    (void)OPS; (void)OPS_S; (void)OPS_X; (void)full_packet;    /* helpers not every scenario uses (no compiler-specific attribute: MSVC builds this too) */
    R.own = enc("N0CALL"); R.can = 3; R.generation = 1; R.now = 100000;
    m17_tnc_config_t cfg = {0, 0, M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_PACKET | M17L_CAP_TX_STREAM, 10, "test", "next"};
    m17l_port_init(&P, &OPS_R, &cfg);
    m17l_role_init(&ROLE);

    /* 1. HANDHELD is the safe default; a role value that does not exist is refused and changes nothing */
    CHECK(ROLE.role == M17L_DEVROLE_HANDHELD);
    CHECK(!m17l_role_set(&ROLE, &P, 3) && !m17l_role_set(&ROLE, &P, 255) && ROLE.role == M17L_DEVROLE_HANDHELD && ROLE.switches == 0);

    /* 2. no host and nothing heard: the screen reports exactly that, and nothing is a made-up value */
    m17l_gwstat_t s = status();
    CHECK(s.role == M17L_DEVROLE_HANDHELD && !s.session && s.auth == M17L_AUTH_NO_SESSION);
    CHECK(!(s.valid & M17L_GWS_V_LAST_RX) && (s.valid & M17L_GWS_V_SESSION) && (s.valid & M17L_GWS_V_CHANNEL));
    CHECK(s.rx_lsf == 0 && s.err_ring_drops == 0 && s.caps == P.tnc.cfg.capabilities);
    m17l_role_set(&ROLE, NULL, M17L_DEVROLE_GATEWAY);               /* no port in this build: just the label */
    m17l_gwstat_t none;
    m17l_role_status(&ROLE, NULL, NULL, 0, &none);
    CHECK(none.valid == 0 && none.role == M17L_DEVROLE_GATEWAY);    /* every field UNKNOWN */
    m17l_role_init(&ROLE);

    /* 3. selecting a role authorizes nothing: no session, no arming, no TX, from any starting point */
    CHECK(m17l_role_set(&ROLE, &P, M17L_DEVROLE_GATEWAY) && ROLE.role == M17L_DEVROLE_GATEWAY);
    CHECK(!m17l_port_armed(&P) && !m17l_port_confirm_pending(&P) && R.submits == 0 && R.sbegins == 0);
    s = status();
    CHECK(s.auth == M17L_AUTH_NO_SESSION && s.role == M17L_DEVROLE_GATEWAY);

    /* 4. a host appears: still no authorization until the operator answers */
    R.now += 1000;
    ctl(M17L_OP_PING); (void)drain();
    s = status();
    CHECK(s.session && s.auth == M17L_AUTH_NONE);
    CHECK((s.valid & M17L_GWS_V_HOSTROLE) && s.host_role == M17L_ROLE_NONE);   /* this build knows the host role: none declared */
    arm();
    s = status();
    CHECK(s.auth == M17L_AUTH_ASKED && !m17l_port_armed(&P));
    /* role change while the question is open: the question is withdrawn, the operator's yes is not carried over */
    CHECK(m17l_role_set(&ROLE, &P, M17L_DEVROLE_PC) && !m17l_port_confirm_pending(&P) && ROLE.rights_dropped == 1);
    m17l_port_confirm(&P, true); m17l_port_poll(&P);
    CHECK(!m17l_port_armed(&P));

    /* 5. armed host, then a role change: rights dropped, never restored by later polls or later host traffic */
    arm_yes();
    CHECK(m17l_port_armed(&P) && status().auth == M17L_AUTH_ARMED);
    CHECK(m17l_role_set(&ROLE, &P, M17L_DEVROLE_HANDHELD));
    CHECK(!m17l_port_armed(&P) && status().auth == M17L_AUTH_NONE);
    for (int i = 0; i < 5; i++) { R.now += 500; m17l_port_poll(&P); ctl(M17L_OP_PING); (void)drain(); }
    CHECK(!m17l_port_armed(&P) && R.submits == 0);
    uint8_t hello[5] = {0, 'h', 'e', 'l', 'p'};
    host(0, 0, hello, 5);                                           /* a TX frame with no rights: refused */
    CHECK(R.submits == 0);
    uint32_t sw = ROLE.switches;
    CHECK(m17l_role_set(&ROLE, &P, M17L_DEVROLE_HANDHELD) && ROLE.switches == sw);   /* the same role: nothing happens */

    /* 6. role change in the middle of a host stream: the stream is aborted and the rights are gone */
    arm_yes();
    uint8_t dl[30];
    make_lsf(dl, 0xFFFFFFFFFFFFull, R.own, 3, 0);
    dl[13] = (uint8_t)((dl[13] & 0x80) | 0x03);
    { uint16_t c = m17kiss_crc16(dl, 28); dl[28] = (uint8_t)(c >> 8); dl[29] = (uint8_t)c; }
    host(2, 0, dl, 30);
    CHECK(P.tnc.state == M17_TNC_STREAM && R.sbegins == 1);
    int ends = R.sends;
    CHECK(m17l_role_set(&ROLE, &P, M17L_DEVROLE_GATEWAY));
    CHECK(P.tnc.state == M17_TNC_IDLE && !m17l_port_armed(&P) && R.sends == ends + 1 && R.saborts >= 1);
    CHECK(ROLE.streams_aborted == 1);
    { m17kiss_stream_frame_t f; memset(&f, 0, sizeof f); uint8_t b[M17KISS_STREAM_FRAME_LEN]; m17kiss_stream_frame_pack(&f, b);
      int fr = R.sframes; host(2, 0, b, sizeof b); m17l_port_poll(&P); CHECK(R.sframes == fr); }   /* late frames go nowhere */

    /* 7. host loss of authorization: the host's own disarm, and the operator's disarm, both end it for good */
    arm_yes();
    CHECK(m17l_port_armed(&P));
    ctl(M17L_OP_TX_DISARM); (void)drain(); m17l_port_poll(&P);
    CHECK(!m17l_port_armed(&P) && status().auth == M17L_AUTH_NONE);
    arm_yes();
    m17l_port_disarm(&P);                                           /* the operator's Disarm row */
    CHECK(!m17l_port_armed(&P));

    /* 8. host disconnect / process crash / Pi reboot / cable removal: all look the same to the radio, silence.
     * After M17L_SESSION_MS the session and the rights end; the host's return does not bring them back */
    arm_yes();
    CHECK(m17l_port_armed(&P));
    R.now += M17L_SESSION_MS + 1; m17l_port_poll(&P);
    s = status();
    CHECK(!s.session && s.auth == M17L_AUTH_NO_SESSION && !m17l_port_armed(&P) && s.role == M17L_DEVROLE_GATEWAY);
    R.now += 2000; ctl(M17L_OP_GET_INFO); (void)drain();           /* the host is back (new GET_INFO) */
    s = status();
    CHECK(s.session && s.auth == M17L_AUTH_NONE && !m17l_port_armed(&P));
    host(0, 0, hello, 5);
    CHECK(R.submits == 0);                                          /* reconnection alone transmits nothing */
    /* the role survives the disconnect (it is the operator's choice), authorization does not */
    CHECK(ROLE.role == M17L_DEVROLE_GATEWAY);

    /* 9. a half-written cable: garbage and a cut frame never arm or transmit */
    uint8_t junk[] = {0xC0, 0x00, 0x01, 0xC0, 0xC0, 0x42, 0xDB, 0x00};
    m17l_port_feed(&P, junk, sizeof junk);
    CHECK(!m17l_port_armed(&P) && R.submits == 0);

    /* 10. what was heard: last station and age, counters; the ring and the TNC report errors, never hide them */
    uint8_t lsf[30];
    make_lsf(lsf, 0xFFFFFFFFFFFFull, enc("AB1CD"), 3, 0);
    R.now += 100;
    m17l_port_rx_lsf(&P, lsf);
    R.now += 2500;
    s = status();
    CHECK((s.valid & M17L_GWS_V_LAST_RX) && s.last_rx_src == enc("AB1CD") && s.last_rx_age_ms == 2500);
    CHECK(s.rx_lsf >= 1);
    for (int i = 0; i < 200; i++) m17l_port_rx_stream(&P, 0, (uint8_t[5]){0}, (uint16_t)i, (uint8_t[16]){0}, 0, false);
    s = status();
    CHECK(s.err_ring_drops > 0);                                    /* more than the ring holds: counted, not hidden */
    /* a station heard with no host on the cable is still shown (the screen is for the operator) */
    R.now += M17L_SESSION_MS + 1; m17l_port_poll(&P);
    make_lsf(lsf, 0xFFFFFFFFFFFFull, enc("XY9Z"), 3, 0);
    m17l_port_rx_lsf(&P, lsf);
    s = status();
    CHECK(!s.session && s.last_rx_src == enc("XY9Z") && s.last_rx_age_ms == 0);

    /* 11. radio-reported fields: channel and TX inhibit come from the radio; absent report: UNKNOWN */
    RAD.channel_busy = true; RAD.rx_active = true; RAD.tx_inhibit = true;
    R.now += 1000; ctl(M17L_OP_PING); (void)drain();
    s = status();
    CHECK((s.valid & M17L_GWS_V_CHANNEL) && s.channel_busy && s.rx_active && s.tx_inhibit && s.auth == M17L_AUTH_INHIBITED);
    m17l_gwstat_t u;
    m17l_role_status(&ROLE, &P, NULL, R.now, &u);                   /* the binding gave no radio report */
    CHECK(!(u.valid & M17L_GWS_V_CHANNEL) && !(u.valid & M17L_GWS_V_INHIBIT));

    /* 12. channel change disarms in every role (the existing rule is unchanged) */
    RAD.tx_inhibit = false;
    for (uint8_t role = 0; role < M17L_DEVROLE_COUNT; role++) {
        m17l_role_set(&ROLE, &P, role);
        R.now += 500; ctl(M17L_OP_PING); (void)drain();
        arm_yes();
        CHECK(m17l_port_armed(&P));
        R.generation++; m17l_port_poll(&P);
        CHECK(!m17l_port_armed(&P));
    }

    /* 13. names */
    CHECK(strcmp(m17l_role_name(0), "HANDHELD") == 0 && strcmp(m17l_role_name(1), "GATEWAY") == 0 &&
          strcmp(m17l_role_name(2), "PC / TERMINAL") == 0 && strcmp(m17l_role_name(9), "UNKNOWN") == 0);

    /* 15. ownership and link (phase 2): one acknowledger, and the radio takes the receipts back when the host session ends */
    {
        m17l_role_set(&ROLE, &P, M17L_DEVROLE_HANDHELD);
        R.now += 40000; m17l_port_poll(&P); (void)drain();                /* any old session has ended */
        m17l_gwstat_t g = status();
        CHECK(!g.session && g.ack_owner == M17L_OWNER_RADIO && g.link == M17L_LINK_DISCONNECTED && (g.valid & M17L_GWS_V_OWNER));
        uint32_t lost0 = g.host_role_lost;
        ctl_arg(M17L_OP_GET_INFO, M17L_ROLE_GATEWAY); (void)drain();     /* a host declares the gateway role */
        g = status();
        CHECK(g.session && g.ack_owner == M17L_OWNER_HOST);
        CHECK(g.link == M17L_LINK_DEGRADED && (g.link_why & M17L_LINKWHY_MISMATCH));  /* HANDHELD label, gateway host */
        m17l_role_set(&ROLE, &P, M17L_DEVROLE_GATEWAY);
        g = status();
        CHECK(g.ack_owner == M17L_OWNER_HOST && g.link == M17L_LINK_CONNECTED && g.link_why == 0);
        CHECK(!m17l_port_armed(&P) && g.auth != M17L_AUTH_ARMED);        /* a role, or an owner, authorizes nothing */
        RAD.tx_inhibit = true;
        g = status();
        CHECK(g.link == M17L_LINK_DEGRADED && (g.link_why & M17L_LINKWHY_INHIBIT));
        RAD.tx_inhibit = false;
        /* the host vanishes (crash, Pi reboot, cable out): after the session timeout the radio owns the receipts again,
         * no rights come back, and the loss is counted */
        R.now += 31000; m17l_port_poll(&P); (void)drain();
        g = status();
        CHECK(!g.session && g.ack_owner == M17L_OWNER_RADIO && g.link == M17L_LINK_DISCONNECTED);
        CHECK(g.host_role_lost == lost0 + 1 && g.auth == M17L_AUTH_NO_SESSION && !m17l_port_armed(&P));
        /* the host returns without declaring the gateway role: the radio keeps the receipts; a GATEWAY label is degraded */
        ctl(M17L_OP_PING); (void)drain();
        g = status();
        CHECK(g.session && g.ack_owner == M17L_OWNER_RADIO && g.link == M17L_LINK_DEGRADED && (g.link_why & M17L_LINKWHY_MISMATCH));
        CHECK(!m17l_port_armed(&P));
        m17l_role_set(&ROLE, &P, M17L_DEVROLE_HANDHELD);
        g = status();
        CHECK(g.link == M17L_LINK_CONNECTED);
    }

    /* 14. GET_DEVICE record: a fixed vector shared with tests/sdk/test_gwsession.py (docs/protocol/GATEWAY_SESSION_V1.md) */
    {
        static const char GOLD[] = "0101ff01020d0100001b7f0000a1b2c3d4000009c40000000100000002000000030000000400000005000000060000000700000008000000090000000a0000000b000300020102030005070800011234011234aabbccddeeff00000320";
        m17l_gwstat_t g;
        memset(&g, 0, sizeof g);
        g.valid = M17L_GWS_V_SESSION | M17L_GWS_V_CHANNEL | M17L_GWS_V_LAST_RX | M17L_GWS_V_COUNTERS | M17L_GWS_V_INHIBIT | M17L_GWS_V_HOSTROLE | M17L_GWS_V_OWNER | M17L_GWS_V_HOSTTX | M17L_GWS_V_RXACK;
        g.host_pkt_id = 7; g.host_pkt_result = 8; g.host_pkt_refusal = 0; g.host_pkt_vd_type = 1; g.host_pkt_vd_id = 0x1234;
        g.rxack_result = 1; g.rxack_id = 0x1234; g.rxack_src = 0xAABBCCDDEEFFull; g.rxack_age_ms = 800;
        g.ack_owner = M17L_OWNER_HOST; g.link = M17L_LINK_DEGRADED; g.link_why = M17L_LINKWHY_MISMATCH | M17L_LINKWHY_INHIBIT; g.host_role_lost = 5;
        g.role = M17L_DEVROLE_GATEWAY; g.auth = M17L_AUTH_ARMED; g.session = true; g.channel_busy = true; g.rx_active = true;
        g.host_role = 1; g.caps = 0x1B7F; g.last_rx_src = 0xA1B2C3D4u; g.last_rx_age_ms = 2500;
        g.rx_lsf = 1; g.rx_packets = 2; g.rx_stream_frames = 3; g.tx_packets = 4; g.tx_streams = 5;
        g.err_ring_drops = 6; g.err_untrusted = 7; g.err_tx_rejected = 8; g.err_tx_refused = 9; g.err_stream_aborts = 10; g.err_protocol = 11;
        g.role_switches = 3; g.rights_dropped = 2;
        uint8_t rec[M17L_GWREC_LEN + 4];
        CHECK(m17l_gwstat_encode(&g, rec, M17L_GWREC_LEN - 1) == 0);             /* too small: nothing written */
        CHECK(m17l_gwstat_encode(&g, rec, sizeof rec) == M17L_GWREC_LEN);
        char hex[2 * M17L_GWREC_LEN + 1];
        for (size_t i = 0; i < M17L_GWREC_LEN; i++) snprintf(hex + 2 * i, 3, "%02x", rec[i]);
        if (getenv("M17L_PRINT_GOLD")) printf("GOLD %s\n", hex);
        CHECK(strcmp(hex, GOLD) == 0);
        m17l_gwstat_t d;
        CHECK(m17l_gwstat_decode(rec, M17L_GWREC_LEN, &d) && d.role == g.role && d.auth == g.auth && d.caps == g.caps &&
              d.last_rx_src == g.last_rx_src && d.err_protocol == 11 && d.rights_dropped == 2 && d.tx_streams == 5);
        CHECK(d.ack_owner == M17L_OWNER_HOST && d.link == M17L_LINK_DEGRADED && d.link_why == 3 && d.host_role_lost == 5 && (d.valid & M17L_GWS_V_OWNER));
        CHECK((d.valid & M17L_GWS_V_HOSTTX) && d.host_pkt_id == 7 && d.host_pkt_result == 8 && d.host_pkt_vd_type == 1 && d.host_pkt_vd_id == 0x1234);
        CHECK((d.valid & M17L_GWS_V_RXACK) && d.rxack_result == 1 && d.rxack_id == 0x1234 && d.rxack_src == 0xAABBCCDDEEFFull && d.rxack_age_ms == 800);
        /* an older radio (74 bytes: ownership, no identity block): identity is UNKNOWN */
        CHECK(m17l_gwstat_decode(rec, M17L_GWREC_OWNER, &d) && (d.valid & M17L_GWS_V_OWNER) && !(d.valid & (M17L_GWS_V_HOSTTX | M17L_GWS_V_RXACK)));
        CHECK(!m17l_gwstat_decode(rec, M17L_GWREC_CORE - 1, &d));                /* too short for even the first record */
        /* an older radio sends the first 69 bytes: the ownership block is UNKNOWN, not zero shown as a value */
        CHECK(m17l_gwstat_decode(rec, M17L_GWREC_CORE, &d) && !(d.valid & M17L_GWS_V_OWNER) && d.role == g.role);
        /* a longer v1 record (later additive fields) is read as v1 */
        { uint8_t big[M17L_GWREC_LEN + 8]; memset(big, 0xEE, sizeof big); memcpy(big, rec, M17L_GWREC_LEN);
          CHECK(m17l_gwstat_decode(big, sizeof big, &d) && d.host_role_lost == 5); }
        rec[0] = 2; CHECK(!m17l_gwstat_decode(rec, M17L_GWREC_LEN, &d));         /* unknown version: never guessed */
    }

    /* 16. message identity: a receipt addressed to this station is reported with the id it acknowledges; others are not */
    {
        m17l_gwstat_t g = status();
        CHECK(!(g.valid & M17L_GWS_V_RXACK));       /* nothing yet: UNKNOWN, not zero */
        P.tnc.cfg.own_src = 0x0000A1B2C3D4ull;
        uint8_t lsf16[30] = {0}, td[16];
        const uint64_t me = P.tnc.cfg.own_src, peer = 0x00000000AABBCCull;
        for (unsigned i = 0; i < 6; i++) { lsf16[i] = (uint8_t)(me >> (40 - 8 * i)); lsf16[6 + i] = (uint8_t)(peer >> (40 - 8 * i)); }
        td[0] = 0x00; td[1] = 0xD1; td[2] = 6; td[3] = 0; td[4] = 0x00; td[5] = 0x09; td[6] = 3;
        td[7] = 0x12; td[8] = 0x34; td[9] = 1;                                         /* acked 0x1234, result DUP */
        uint16_t c = m17kiss_crc16(td + 1, 9);
        td[10] = (uint8_t)(c >> 8); td[11] = (uint8_t)c;
        m17l_port_rx_packet(&P, lsf16, td, 12);
        g = status();
        CHECK((g.valid & M17L_GWS_V_RXACK) && g.rxack_id == 0x1234 && g.rxack_result == 1 && g.rxack_src == peer);
        td[10] ^= 0x55;                                                                /* bad CRC: ignored */
        td[8] = 0x99;
        m17l_port_rx_packet(&P, lsf16, td, 12);
        g = status();
        CHECK(g.rxack_id == 0x1234);
        td[8] = 0x34; td[10] ^= 0x55;
        lsf16[5] ^= 0xFF;                                                                /* for another station: ignored */
        td[8] = 0x77; c = m17kiss_crc16(td + 1, 9); td[10] = (uint8_t)(c >> 8); td[11] = (uint8_t)c;
        m17l_port_rx_packet(&P, lsf16, td, 12);
        g = status();
        CHECK(g.rxack_id == 0x1234);
        CHECK(!m17l_port_armed(&P));                                                   /* reading identity never grants TX */
    }

    printf("test_m17link_role: %d checks, %d failures; sizeof(m17l_role_t)=%zu sizeof(m17l_gwstat_t)=%zu\n", checks, fails,
           sizeof(m17l_role_t), sizeof(m17l_gwstat_t));
    return fails != 0;
}
