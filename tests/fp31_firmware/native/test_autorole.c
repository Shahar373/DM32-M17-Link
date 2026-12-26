/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/* The automatic role (firmware/host_interface/m17link_autorole.c) over the real port and TNC. SIMULATION: the radio is a fake
 * m17l_ops_t, the clock is a variable, the store is an array. Nothing here says how the real PTT line or cable behaves. */
#include "m17link_autorole.h"

#include <stdio.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

static struct { uint32_t now, gen; uint64_t own; int submits, withdrawn, sends, aborts; bool waiting, busy, rx; uint8_t pkt; } R;
static m17l_ar_env_t E;
static m17l_port_t P;
static m17l_role_t ROLE;
static m17l_autorole_t A;
static uint8_t SEQ;

static uint32_t now_ms(void *c) { (void)c; return R.now; }
static bool submit(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{ (void)c; (void)dst; (void)type; (void)d; (void)n; R.submits++; R.waiting = true; R.pkt = M17_TNC_PKT_WAITS; return true; }
static void station(void *c, uint64_t *own, uint8_t *can, uint32_t *gen) { (void)c; *own = R.own; *can = 0; *gen = R.gen; }
static bool sbegin(void *c, uint64_t d, uint8_t t) { (void)c; (void)d; (void)t; return true; }
static bool sframe(void *c, const uint8_t p[16], bool eos) { (void)c; (void)p; (void)eos; return true; }
static void send_(void *c, bool aborted) { (void)c; R.sends++; R.aborts += aborted; }
static void rstatus(void *c, m17_tnc_radio_t *o) { (void)c; memset(o, 0, sizeof *o); o->valid = M17_TNC_RS_INHIBIT | M17_TNC_RS_CHANNEL; o->rx_active = o->channel_busy = R.rx; }
static int8_t rssi(void *c) { (void)c; return -100; }
static bool withdraw(void *c) { (void)c; if (!R.waiting) return false; R.waiting = false; R.withdrawn++; R.pkt = M17_TNC_PKT_REFUSED; return true; }
static uint8_t pkt_state(void *c) { (void)c; return R.pkt; }
static size_t role_op(void *c, uint8_t op, const uint8_t *a, const uint8_t **out) { (void)c; return m17l_ar_op(&A, &ROLE, &P, &E, op, a, out); }
static bool role_hold(void *c) { (void)c; return m17l_ar_hold(&A); }
static const m17l_ops_t OPS = {.now_ms = now_ms, .submit_packet = submit, .station = station, .stream_begin = sbegin, .stream_frame = sframe,
                               .stream_end = send_, .radio_status = rstatus, .rx_rssi = rssi, .withdraw = withdraw, .packet_state = pkt_state,
                               .role_op = role_op, .role_hold = role_hold};

static uint64_t enc(const char *s)
{
    uint64_t v = 0;
    for (size_t i = strlen(s); i-- > 0;) v = v * 40 + (uint64_t)(s[i] >= 'A' ? s[i] - 'A' + 1 : s[i] - '0' + 27);
    return v;
}

static void poll(void) { m17l_port_poll(&P); m17l_ar_poll(&A, &ROLE, &P, &E); }

/* the last control answer: opcode, arguments */
static uint8_t OP, ARGS[128]; static size_t N;
static void drain(void)
{
    static kiss_decoder_t d; static bool init;
    uint8_t buf[64]; size_t n;
    if (!init) { kiss_decoder_init(&d); init = true; }
    OP = 0; N = 0;
    while ((n = m17l_port_output(&P, buf, sizeof buf)) > 0)
        for (size_t off = 0; off < n;) {
            size_t u = 0; m17l_ctl_t c;
            if (kiss_decoder_feed(&d, buf + off, n - off, &u) == KISS_DEC_FRAME && d.frame[0] == KISS_CMD_SETHARDWARE &&
                m17l_ctl_parse(d.frame + 1, d.frame_len - 1, &c)) { OP = c.opcode; N = c.args_len; memcpy(ARGS, c.args, N < sizeof ARGS ? N : sizeof ARGS); }
            off += u;
        }
}

static void host(uint8_t port, const uint8_t *p, size_t n, uint8_t cmd)
{
    static uint8_t buf[KISS_ENCODED_MAX(1100)];
    m17l_port_feed(&P, buf, kiss_encode(port, cmd, p, n, buf, sizeof buf));
    poll();
    drain();
}

static void ctl_as(uint8_t seq, uint8_t op, const uint8_t *a, size_t n)
{
    uint8_t b[64];
    host(0, b, m17l_ctl_build(op, seq, a, n, b, sizeof b), KISS_CMD_SETHARDWARE);
}
static void ctl(uint8_t op, const uint8_t *a, size_t n) { ctl_as(++SEQ, op, a, n); }

static void info(uint8_t role) { ctl(M17L_OP_GET_INFO, &role, 1); }
static uint8_t REQ[16];
static uint8_t *req(const char *call, uint32_t caps, uint32_t nonce)
{
    uint64_t c = enc(call);
    REQ[0] = 1; REQ[1] = M17L_ROLE_GATEWAY;
    for (int i = 0; i < 6; i++) REQ[2 + i] = (uint8_t)(c >> (40 - 8 * i));
    for (int i = 0; i < 4; i++) { REQ[8 + i] = (uint8_t)(caps >> (24 - 8 * i)); REQ[12 + i] = (uint8_t)(nonce >> (24 - 8 * i)); }
    return REQ;
}
static uint8_t attach(uint32_t nonce) { ctl(M17L_OP_HOST_ATTACH, req("4X1ABC", 7, nonce), 16); return OP == (M17L_OP_HOST_ATTACH | 0x80) && N == 21 ? ARGS[0] : 0xEE; }
/* what the operator does: the host asks, the radio's key says yes */
static void allow(void) { ctl(M17L_OP_TX_ARM_REQUEST, NULL, 0); CHECK(m17l_port_confirm_pending(&P)); m17l_port_confirm(&P, true); poll(); CHECK(m17l_port_armed(&P)); }
static void status(void) { ctl(M17L_OP_GET_STATUS, NULL, 0); }
static void packet(void) { static const uint8_t m[] = "x"; status(); host(0, m, 1, KISS_CMD_DATA); }
static void press(void) { E.ptt = true; E.ptt_events++; poll(); }
static void release(void) { E.ptt = false; poll(); }
static void wait_(uint32_t ms) { for (uint32_t t = 0; t < ms; t += 20) { R.now += 20; poll(); } }

static void boot(uint8_t policy)
{
    static const m17_tnc_config_t cfg = {0, 0, M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_PACKET | M17L_CAP_TX_STREAM, 10, "test", "x"};
    memset(&R, 0, sizeof R); memset(&E, 0, sizeof E);
    R.now = 100000; R.gen = 1; R.own = enc("4X1ABC"); SEQ = 0;
    m17l_port_init(&P, &OPS, &cfg);
    m17l_role_init(&ROLE);
    m17l_ar_init(&A, &E);
    if (policy != M17L_POLICY_AUTO) CHECK(m17l_ar_policy(&A, &ROLE, &P, &E, policy, M17L_ROLESRC_STORED));
    poll();
}
static void gateway(uint32_t nonce) { boot(M17L_POLICY_AUTO); info(M17L_ROLE_GATEWAY); CHECK(attach(nonce) == M17L_ATTACH_OK); CHECK(ROLE.role == M17L_DEVROLE_GATEWAY); }

static void evidence(void)
{
    boot(M17L_POLICY_AUTO);
    CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && A.why == M17L_ROLEWHY_NO_SESSION && A.evidence == 0);   /* a cable alone: silence */
    ctl(M17L_OP_PING, NULL, 0);
    CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && A.why == M17L_ROLEWHY_NOT_DECLARED);                    /* a program that talks */
    CHECK(attach(5) == M17L_ATTACH_NOT_DECLARED);
    info(M17L_ROLE_GATEWAY);
    CHECK(P.tnc.cfg.capabilities & M17L_CAP_ROLE_AUTO);
    CHECK(!(P.tnc.cfg.capabilities & M17L_CAP_IDENT));
    CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && A.why == M17L_ROLEWHY_NOT_ATTACHED);                    /* an FP3-era gateway */
    ctl(M17L_OP_HOST_ATTACH, req("4Z9XYZ", 7, 6), 16); CHECK(ARGS[0] == M17L_ATTACH_CALLSIGN && A.why == M17L_ROLEWHY_CALLSIGN);
    ctl(M17L_OP_HOST_ATTACH, req("4X1ABC", 5, 7), 16); CHECK(ARGS[0] == M17L_ATTACH_CAPS && A.why == M17L_ROLEWHY_CAPS);
    req("4X1ABC", 7, 8)[0] = 2; ctl(M17L_OP_HOST_ATTACH, REQ, 16); CHECK(ARGS[0] == M17L_ATTACH_BAD_VERSION);
    req("4X1ABC", 7, 8)[1] = 0; ctl(M17L_OP_HOST_ATTACH, REQ, 16); CHECK(ARGS[0] == M17L_ATTACH_BAD_ROLE);
    CHECK(attach(0) == M17L_ATTACH_STALE);
    ctl(M17L_OP_HOST_ATTACH, REQ, 15); CHECK(OP == (M17L_OP_ERROR | 0x80) && ARGS[1] == M17L_ERR_BAD_LENGTH);
    ctl(M17L_OP_IDENT, NULL, 0); CHECK(OP == (M17L_OP_ERROR | 0x80) && ARGS[1] == M17L_ERR_UNKNOWN_OPCODE);
    CHECK(ROLE.role == M17L_DEVROLE_HANDHELD);
    CHECK(attach(9) == M17L_ATTACH_OK);
    CHECK(ROLE.role == M17L_DEVROLE_GATEWAY && A.evidence == M17L_REV_ALL && A.why == M17L_ROLEWHY_NONE);
    CHECK(!m17l_port_armed(&P) && !m17l_port_confirm_pending(&P));                                     /* never a permission */
    packet(); CHECK(R.submits == 0 && P.tnc.last_refusal == M17_TNC_REFUSE_NOT_ARMED);
    ctl(M17L_OP_ROLE_GET, NULL, 0);
    CHECK(N == 20 && ARGS[0] == 1 && ARGS[1] == 0 && ARGS[2] == 1 && ARGS[3] == M17L_ROLESRC_AUTO && ARGS[4] == 63 && ARGS[5] == 0 && ARGS[6] == 1 &&
          ARGS[8] == 0 && ARGS[10] == 0 && ARGS[11] == 0 && ARGS[15] == 9);
    CHECK(attach(9) == M17L_ATTACH_OK && ROLE.role == M17L_DEVROLE_GATEWAY);                           /* its answer was lost: the same again */
    boot(M17L_POLICY_AUTO); R.own = 0; info(M17L_ROLE_GATEWAY); CHECK(attach(1) == M17L_ATTACH_NO_STATION);
}

static void losses(void)
{
    static const uint8_t none = M17L_ROLE_NONE;
    gateway(10); allow(); packet(); CHECK(R.submits == 1);                                             /* silence, with a packet waiting */
    wait_(M17_TNC_PRESENT_MS + 40);
    CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && A.why == M17L_ROLEWHY_STALE && !m17l_port_armed(&P) && R.withdrawn == 1 && A.losses == 1);
    status(); wait_(100); CHECK(ROLE.role == M17L_DEVROLE_HANDHELD);                                   /* it speaks again: nothing comes back by itself */
    CHECK(attach(10) == M17L_ATTACH_STALE); CHECK(attach(11) == M17L_ATTACH_OK && ROLE.role == M17L_DEVROLE_GATEWAY && !m17l_port_armed(&P));
    CHECK(R.submits == 1);

    gateway(20); allow(); wait_(M17L_SESSION_MS + 40);                                                 /* the cable is out */
    CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && A.why == M17L_ROLEWHY_NO_SESSION && !m17l_port_session(&P));

    gateway(30); allow(); SEQ = 100; info(M17L_ROLE_GATEWAY);                                          /* another program, or the same started again */
    CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && !m17l_port_armed(&P) && A.why == M17L_ROLEWHY_NOT_ATTACHED);
    gateway(31); ctl_as(200, M17L_OP_HOST_ATTACH, req("4X1ABC", 7, 32), 16);                           /* it did not say who it is */
    CHECK(ARGS[0] != M17L_ATTACH_OK && ROLE.role == M17L_DEVROLE_HANDHELD);

    gateway(40); allow(); R.gen++; poll(); CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && !m17l_port_armed(&P));   /* another channel */
    gateway(41); allow(); R.own = enc("4Z9XYZ"); poll(); CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && A.why == M17L_ROLEWHY_CALLSIGN);
    gateway(42); allow(); ctl(M17L_OP_GET_INFO, &none, 1); CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && !m17l_port_armed(&P));
    gateway(43); allow(); ctl(M17L_OP_HOST_DETACH, (const uint8_t[]){0, 0, 0, 1}, 4); CHECK(ROLE.role == M17L_DEVROLE_GATEWAY && m17l_port_armed(&P));
    ctl(M17L_OP_HOST_DETACH, (const uint8_t[]){0, 0, 0, 43}, 4); CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && !m17l_port_armed(&P));
    gateway(44); allow(); CHECK(attach(0) != M17L_ATTACH_OK && ROLE.role == M17L_DEVROLE_HANDHELD && !m17l_port_armed(&P));
    gateway(45); for (int i = 0; i < 100; i++) { wait_(1000); status(); } CHECK(ROLE.role == M17L_DEVROLE_GATEWAY && A.losses == 0);   /* a live one stays */
    boot(M17L_POLICY_AUTO); CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && !A.attached && !m17l_port_armed(&P));    /* a restart keeps nothing of it */
}

static void local_ptt(void)
{
    gateway(50); allow(); packet(); CHECK(R.submits == 1 && R.waiting);
    press();
    CHECK(!m17l_port_armed(&P) && !R.waiting && R.withdrawn == 1 && ROLE.role == M17L_DEVROLE_HANDHELD && A.why == M17L_ROLEWHY_LOCAL_PTT);
    packet(); CHECK(R.submits == 1 && P.tnc.last_refusal == M17_TNC_REFUSE_LOCAL_PTT);
    CHECK(attach(51) == M17L_ATTACH_LOCAL_PTT);
    release(); wait_(1000);
    packet(); CHECK(R.submits == 1 && P.tnc.last_refusal == M17_TNC_REFUSE_LOCAL_PTT);                  /* released is not enough */
    CHECK(attach(51) == M17L_ATTACH_STALE && attach(52) == M17L_ATTACH_OK && ROLE.role == M17L_DEVROLE_GATEWAY);
    packet(); CHECK(R.submits == 1 && P.tnc.last_refusal == M17_TNC_REFUSE_NOT_ARMED);                  /* the operator is asked again */
    allow(); packet(); CHECK(R.submits == 2);                                                          /* only what is new */
    ctl(M17L_OP_ROLE_GET, NULL, 0); CHECK(ARGS[17] == 1 && ARGS[19] == 1);

    gateway(60); allow(); E.ptt_events++; poll();                                                      /* pressed and released between two polls */
    CHECK(m17l_ar_hold(&A) && !m17l_port_armed(&P));
    SEQ = 90; info(M17L_ROLE_GATEWAY); CHECK(!m17l_ar_hold(&A) && !m17l_port_armed(&P));                 /* a new program: no permission either */

    gateway(61); allow();                                                                              /* during the computer's stream, where the key can be seen */
    uint8_t lsf[30] = {0}; uint64_t own = R.own;
    for (int i = 0; i < 6; i++) { lsf[i] = 0xFF; lsf[6 + i] = (uint8_t)(own >> (40 - 8 * i)); }
    lsf[13] = 0x05; uint16_t c = m17kiss_crc16(lsf, 28); lsf[28] = (uint8_t)(c >> 8); lsf[29] = (uint8_t)c;
    status(); host(M17KISS_PORT_STREAM, lsf, 30, KISS_CMD_DATA); CHECK(P.tnc.state == M17_TNC_STREAM);
    press(); CHECK(P.tnc.state == M17_TNC_IDLE && R.aborts == 1 && P.tnc.stream_result == M17_TNC_RESULT_ABORTED);
    release();

    /* the operator breaks into a transmission: the wire is grounded, so the data stops and no press is seen (S8-01). E.starved is the binding's sum */
    gateway(62); allow();
    status(); host(M17KISS_PORT_STREAM, lsf, 30, KISS_CMD_DATA); CHECK(P.tnc.state == M17_TNC_STREAM);
    R.now += 80; m17l_port_poll(&P); CHECK(m17l_port_armed(&P) && P.tnc.state == M17_TNC_STREAM);          /* 80 ms: a slow program keeps it */
    R.now += 1; m17l_port_poll(&P);
    CHECK(P.tnc.stream_result == M17_TNC_RESULT_UNDERRUN && !m17l_port_armed(&P));                      /* at once, not at the role's next look */
    E.starved++;
    poll(); CHECK(!A.attached && m17l_ar_hold(&A) && ROLE.role == M17L_DEVROLE_HANDHELD && A.why == M17L_ROLEWHY_LOCAL_PTT);
    uint16_t seen = A.ptt_count; int was = R.submits;
    packet(); CHECK(R.submits == was && P.tnc.last_refusal == M17_TNC_REFUSE_LOCAL_PTT);
    wait_(1000); CHECK(m17l_ar_hold(&A) && A.ptt_count == seen);                                       /* once; and it is not counted as a press */
    CHECK(attach(64) == M17L_ATTACH_OK && !m17l_port_armed(&P));
    E.starved++;                                                                                       /* an attach cannot slip in before the role has looked */
    CHECK(attach(65) == M17L_ATTACH_LOCAL_PTT && !A.attached); poll(); CHECK(!m17l_port_armed(&P) && ROLE.role == M17L_DEVROLE_HANDHELD);
}

static void manual(void)
{
    gateway(70); allow();
    CHECK(m17l_ar_policy(&A, &ROLE, &P, &E, M17L_POLICY_STANDALONE, M17L_ROLESRC_RADIO_KEY));
    CHECK(ROLE.role == M17L_DEVROLE_HANDHELD && !m17l_port_armed(&P) && A.why == M17L_ROLEWHY_MANUAL);
    CHECK(attach(71) == M17L_ATTACH_OK && ROLE.role == M17L_DEVROLE_HANDHELD);                          /* the computer cannot change it */
    CHECK(m17l_ar_policy(&A, &ROLE, &P, &E, M17L_POLICY_AUTO, M17L_ROLESRC_RADIO_KEY) && ROLE.role == M17L_DEVROLE_GATEWAY && !m17l_port_armed(&P));
    CHECK(!m17l_ar_policy(&A, &ROLE, &P, &E, 4, M17L_ROLESRC_RADIO_KEY) && A.policy == M17L_POLICY_AUTO);

    boot(M17L_POLICY_GATEWAY);                                                                         /* chosen by hand, no computer at all */
    CHECK(ROLE.role == M17L_DEVROLE_GATEWAY && !m17l_port_armed(&P));
    ctl(M17L_OP_ROLE_GET, NULL, 0); CHECK(ARGS[1] == 2 && ARGS[2] == 1 && ARGS[3] == M17L_ROLESRC_STORED && ARGS[8] == 0xFF);
    info(M17L_ROLE_GATEWAY); allow(); packet(); CHECK(R.submits == 1);                                 /* FP3's own way still works */
    press(); release(); packet(); CHECK(P.tnc.last_refusal != M17_TNC_REFUSE_LOCAL_PTT);               /* and an unattached host never sees 13 */
    boot(M17L_POLICY_TERMINAL); CHECK(ROLE.role == M17L_DEVROLE_PC);

    gateway(72); allow(); CHECK(m17l_ar_policy(&A, &ROLE, &P, &E, M17L_POLICY_GATEWAY, M17L_ROLESRC_RADIO_KEY));    /* same role, by hand now */
    CHECK(ROLE.role == M17L_DEVROLE_GATEWAY && !m17l_port_armed(&P));
}

static void busy(void)
{
    boot(M17L_POLICY_AUTO); info(M17L_ROLE_GATEWAY); E.busy = true;
    CHECK(attach(80) == M17L_ATTACH_OK && ROLE.role == M17L_DEVROLE_HANDHELD && A.why == M17L_ROLEWHY_BUSY);
    ctl(M17L_OP_ROLE_GET, NULL, 0); CHECK(ARGS[6] == (M17L_RRF_ATTACHED | M17L_RRF_DEFERRED) && ARGS[2] == 0);
    wait_(500); CHECK(ROLE.role == M17L_DEVROLE_HANDHELD);
    E.busy = false; poll(); CHECK(ROLE.role == M17L_DEVROLE_GATEWAY && A.why == 0);
    E.busy = true; poll(); CHECK(ROLE.role == M17L_DEVROLE_GATEWAY);                                    /* a call does not take it away */
    R.gen++; poll(); CHECK(ROLE.role == M17L_DEVROLE_HANDHELD);                                         /* but losing it does not wait for the call's end */
}

/* one answer to a message, whoever gives it: the radio's rule is one expression, so it is always exactly one */
static void one_owner(void)
{
    gateway(90); CHECK(m17l_port_host_acks(&P));
    press(); CHECK(!m17l_port_host_acks(&P));                         /* the computer is refused from here on (13), so it cannot answer */
    release(); status(); wait_(1000); status(); CHECK(!m17l_port_host_acks(&P));     /* still talking, still declared: still the radio's */
    CHECK(attach(90) == M17L_ATTACH_STALE && !m17l_port_host_acks(&P));
    CHECK(attach(91) == M17L_ATTACH_OK && m17l_port_host_acks(&P));   /* a new attach takes them, whole */
    wait_(M17L_OWNER_MS + 40); CHECK(!m17l_port_host_acks(&P) && ROLE.role == M17L_DEVROLE_HANDHELD);
    status(); CHECK(m17l_port_host_acks(&P));                         /* FP3's rule (HOST_CONTRACT.md), unchanged by the role */
    gateway(92); press(); release(); /* silent through a long reception: the session is kept */
    for (uint32_t t = 0; t < M17L_SESSION_MS + 1000; t += 20) { P.rx_call = true; P.rx_seen_ms = R.now; wait_(20); }
    CHECK(m17l_port_session(&P) && m17l_ar_hold(&A) && !m17l_port_host_acks(&P));
    wait_(M17L_SESSION_MS + 1000); CHECK(!m17l_port_session(&P) && !m17l_ar_hold(&A) && !m17l_port_host_acks(&P));
    boot(M17L_POLICY_GATEWAY); info(M17L_ROLE_GATEWAY); allow();      /* FP3's gateway, never attached: no hold, it may send, it answers */
    press(); release(); CHECK(m17l_port_host_acks(&P)); packet(); CHECK(R.submits == 1);
}

/* ---- the chosen policy over a restart: SIMULATED. Two slots of 8 bytes, written one after the other a byte at a time -------- */
static uint8_t STORE[2][8];
static bool slot_ok(const uint8_t *s) { return s[0] == 0x52 && s[2] < M17L_POLICY_COUNT && m17kiss_crc16(s, 6) == (uint16_t)(s[6] << 8 | s[7]); }
static int newest(void)
{
    bool a = slot_ok(STORE[0]), b = slot_ok(STORE[1]);
    return a && b ? ((int8_t)(STORE[1][1] - STORE[0][1]) > 0 ? 1 : 0) : a ? 0 : b ? 1 : -1;
}
static uint8_t stored(void) { int i = newest(); return i < 0 ? M17L_POLICY_AUTO : STORE[i][2]; }
static void store(uint8_t policy, int power_cut)      /* power_cut: bytes written before it, 16 = erase and write done */
{
    int i = newest(), to = i < 0 ? 0 : 1 - i, n = 0;
    uint8_t s[8] = {0x52, (uint8_t)(i < 0 ? 1 : STORE[i][1] + 1), policy, 0, 0, 0};
    uint16_t c = m17kiss_crc16(s, 6);
    s[6] = (uint8_t)(c >> 8); s[7] = (uint8_t)c;
    for (int k = 0; k < 8 && n < power_cut; k++, n++) STORE[to][k] = 0xFF;
    for (int k = 0; k < 8 && n < power_cut; k++, n++) STORE[to][k] = s[k];
}
static void restarts(void)
{
    memset(STORE, 0xFF, sizeof STORE);
    CHECK(stored() == M17L_POLICY_AUTO);
    for (int from = 0; from < M17L_POLICY_COUNT; from++)
        for (int to = 0; to < M17L_POLICY_COUNT; to++)
            for (int cut = 0; cut <= 16; cut++) {
                memset(STORE, 0xFF, sizeof STORE);
                store((uint8_t)to, 16); store((uint8_t)from, 16);
                store((uint8_t)to, cut);
                CHECK(stored() == (cut == 16 ? to : from));             /* the old choice or the new one, nothing else */
                boot(stored());
                CHECK(!m17l_port_armed(&P) && !A.attached && !m17l_ar_hold(&A));
                CHECK(ROLE.role == (stored() == M17L_POLICY_GATEWAY ? M17L_DEVROLE_GATEWAY : stored() == M17L_POLICY_TERMINAL ? M17L_DEVROLE_PC : M17L_DEVROLE_HANDHELD));
            }
}

/* whatever a computer sends: no permission without the operator, no Gateway without every proof */
static void anything(void)
{
    uint32_t x = 1;
    boot(M17L_POLICY_AUTO);
    for (int i = 0; i < 200000; i++) {
        x = x * 1664525u + 1013904223u;
        uint32_t r = x >> 8;
        switch (r % 12) {
        case 0: info((uint8_t)((r >> 5) % 3 ? 1 : 0)); break;
        case 1: case 2: (void)attach((r >> 5) % 50); break;
        case 3: status(); break;
        case 4: SEQ = (uint8_t)(r >> 5); break;
        case 5: E.ptt = !E.ptt; E.ptt_events = (uint16_t)(E.ptt_events + E.ptt); break;
        case 6: E.busy = !E.busy; break;
        case 7: wait_((r >> 5) % 15000); break;
        case 8: if ((r >> 5) % 8 == 0) R.gen++; break;
        case 9: packet(); break;
        case 10: ctl(M17L_OP_TX_ARM_REQUEST, NULL, 0); break;          /* nobody says yes */
        default: ctl((uint8_t)((r >> 5) % 16), REQ, (r >> 9) % 17); break;
        }
        poll();
        if (m17l_port_armed(&P) || R.submits) { CHECK(!"permission without the operator"); return; }
        if (ROLE.role == M17L_DEVROLE_GATEWAY && (!A.attached || A.evidence != M17L_REV_ALL || E.ptt)) { CHECK(!"Gateway without proof"); return; }
    }
    CHECK(ROLE.switches > 50);
}

int main(void)
{
    evidence(); losses(); local_ptt(); manual(); busy(); one_owner(); restarts(); anything();
    printf("%d checks, %d failures\n", checks, fails);
    return fails != 0;
}
