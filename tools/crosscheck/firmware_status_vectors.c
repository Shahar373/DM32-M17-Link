/* SPDX-License-Identifier: MIT */
/* Conformance vectors: drives the firmware's own TNC (firmware/host_interface/m17_tnc.c) through host-TX scenarios
 * and prints every GET_INFO / GET_STATUS answer it serializes, as JSON lines. The Python SDK's parser and completion
 * logic are tested against these exact bytes (tests/sdk/test_firmware_status_conformance.py).
 *
 * Build and run with tools/crosscheck/firmware_status_vectors.py (it compiles this file against a firmware tree).
 * The radio side (m17_tnc_radio_t) is faked here, as in Session 2's tests/unit/test_tnc.c: these vectors show what
 * the TNC serializes for a given radio state, not what the DM32's radio layer reports. SIMULATION only. */
#include "m17_tnc.h"

#include <stdio.h>
#include <string.h>

static struct {
    uint32_t now;
    uint8_t out[16384];
    size_t out_len;
    bool confirm, modem_full;
} R;
static m17_tnc_radio_t RS;

static uint32_t now_ms(void *c) { (void)c; return R.now; }
static void host_write(void *c, const uint8_t *d, size_t n)
{ (void)c; if (R.out_len + n <= sizeof R.out) { memcpy(R.out + R.out_len, d, n); R.out_len += n; } }
static bool tx_packet(void *c, const uint8_t l[30], const uint8_t *h, size_t nh, const uint8_t *d, size_t n)
{ (void)c; (void)l; (void)h; (void)nh; (void)d; (void)n; return true; }
static bool tx_begin(void *c, const uint8_t l[30]) { (void)c; (void)l; RS.busy = true; return true; }
static bool tx_frame(void *c, uint16_t fn, bool eos, const uint8_t p[16])
{ (void)c; (void)fn; (void)eos; (void)p; if (R.modem_full) return false; if (RS.queued < 8) RS.queued++; return true; }
static void tx_end(void *c, bool aborted) { (void)c; if (aborted) { RS.busy = false; RS.queued = 0; } }
static bool confirmed(void *c) { (void)c; return R.confirm; }
static void polarity(void *c, bool r, bool t) { (void)c; (void)r; (void)t; }
static void radio_status(void *c, m17_tnc_radio_t *o) { (void)c; *o = RS; }

static uint64_t enc(const char *s)
{
    uint64_t v = 0;
    for (size_t i = strlen(s); i-- > 0;) {
        char ch = s[i];
        int k = ch >= 'A' && ch <= 'Z' ? ch - 'A' + 1 : ch >= '0' && ch <= '9' ? ch - '0' + 27 : 39;
        v = v * 40 + (uint64_t)k;
    }
    return v;
}

static void send(m17_tnc_t *t, uint8_t port, uint8_t cmd, const uint8_t *p, size_t n)
{
    static uint8_t buf[KISS_ENCODED_MAX(1100)];
    size_t k = kiss_encode(port, cmd, p, n, buf, sizeof buf);
    m17_tnc_host_bytes(t, buf, k);
}

static void ctl(m17_tnc_t *t, uint8_t op)
{
    uint8_t b[80];
    size_t k = m17l_ctl_build(op, 1, NULL, 0, b, sizeof b);
    send(t, 0, KISS_CMD_SETHARDWARE, b, k);
}

/* the argument bytes of the last control answer in R.out (after the 8-byte control header) */
static void emit(const char *scenario, const char *what, uint8_t op)
{
    kiss_decoder_t d;
    kiss_decoder_init(&d);
    size_t off = 0;
    const uint8_t *ans = NULL;
    size_t alen = 0;
    static uint8_t keep[KISS_MAX_FRAME];
    while (off < R.out_len) {
        size_t u = 0;
        if (kiss_decoder_feed(&d, R.out + off, R.out_len - off, &u) == KISS_DEC_FRAME && d.frame_len > 8 &&
            d.frame[6] == (op | 0x80)) {
            memcpy(keep, d.frame, d.frame_len);
            ans = keep + 8;
            alen = d.frame_len - 8;
        }
        off += u;
    }
    R.out_len = 0;
    printf("{\"scenario\": \"%s\", \"what\": \"%s\", \"hex\": \"", scenario, what);
    for (size_t i = 0; ans && i < alen; i++) printf("%02x", ans[i]);
    printf("\"}\n");
}

static void status(m17_tnc_t *t, const char *scenario, const char *what)
{
    R.out_len = 0;
    ctl(t, M17L_OP_GET_STATUS);
    emit(scenario, what, M17L_OP_GET_STATUS);
}

static void make_lsf(uint8_t lsf[30], uint64_t src, uint8_t can, uint8_t extra13)
{
    memset(lsf, 0, 30);
    memset(lsf, 0xFF, 6);
    for (int i = 0; i < 6; i++) lsf[6 + i] = (uint8_t)(src >> (40 - 8 * i));
    uint16_t type = (uint16_t)(0x0005u | (uint16_t)(can & 0xF) << 7);   /* stream, data, CAN */
    lsf[12] = (uint8_t)(type >> 8);
    lsf[13] = (uint8_t)(type | extra13);
    uint16_t c = m17kiss_crc16(lsf, 28);
    lsf[28] = (uint8_t)(c >> 8);
    lsf[29] = (uint8_t)c;
}

static void frames(m17_tnc_t *t, int from, int n, bool eos_last)
{
    uint8_t fb[26];
    m17kiss_stream_frame_t f;
    memset(&f, 0, sizeof f);
    for (int i = from; i < from + n; i++) {
        f.fn = (uint16_t)i;
        f.eos = eos_last && i == from + n - 1;
        R.now += 40;
        m17kiss_stream_frame_pack(&f, fb);
        send(t, 2, 0, fb, 26);
        m17_tnc_poll(t);
    }
}

static void arm(m17_tnc_t *t)
{
    ctl(t, M17L_OP_TX_ARM_REQUEST);
    R.confirm = true;
    m17_tnc_poll(t);
    R.confirm = false;
    R.out_len = 0;
}

static const uint32_t CAPS = M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_STREAM | M17L_CAP_TX_PACKET;
static m17_tnc_t T;

static void boot(bool ext, bool radio, uint64_t me)
{
    m17_tnc_hal_t hal = {now_ms, host_write, tx_packet, tx_begin, tx_frame, tx_end, confirmed, polarity, NULL,
                         radio ? radio_status : NULL, NULL, NULL, NULL};
    static m17_tnc_config_t cfg;
    cfg = (m17_tnc_config_t){me, 5, CAPS | (ext ? M17L_CAP_STATUS_EXT : 0), 10, "fw", "prof"};
    memset(&R, 0, sizeof R);
    memset(&RS, 0, sizeof RS);
    RS.valid = M17_TNC_RS_ZERO_FILL | M17_TNC_RS_BUSY | M17_TNC_RS_QUEUE | M17_TNC_RS_INHIBIT | M17_TNC_RS_DENY;
    RS.zero_fill = 7;
    RS.capacity = 8;
    m17_tnc_init(&T, &hal, &cfg);
}

static void radio_drained(bool well)
{
    RS.busy = false;
    RS.queued = 0;
    RS.ended_well = well;
}

int main(void)
{
    uint64_t me = enc("N0AAA");
    uint8_t lsf[30];

    /* legacy: no STATUS_EXT capability, answers are byte-identical to v1 */
    boot(false, true, me);
    R.out_len = 0; ctl(&T, M17L_OP_GET_INFO); emit("legacy_v1", "info", M17L_OP_GET_INFO);
    status(&T, "legacy_v1", "idle");

    /* one clean stream, nothing else in between: idle, streaming, draining, sent */
    boot(true, true, me);
    arm(&T);
    status(&T, "v2_clean", "idle");
    make_lsf(lsf, me, 5, 0);
    send(&T, 2, 0, lsf, 30);
    frames(&T, 0, 3, false);
    status(&T, "v2_clean", "streaming");
    frames(&T, 3, 2, true);
    status(&T, "v2_clean", "draining");
    radio_drained(true);
    R.now += 20; m17_tnc_poll(&T);
    status(&T, "v2_clean", "sent");

    /* v2 with a radio that reports its side */
    boot(true, true, me);
    R.out_len = 0; ctl(&T, M17L_OP_GET_INFO); emit("v2", "info", M17L_OP_GET_INFO);
    status(&T, "v2", "idle");
    make_lsf(lsf, me, 5, 0);
    send(&T, 2, 0, lsf, 30);                                  /* not armed */
    status(&T, "v2", "refused_not_armed");
    arm(&T);
    RS.inhibit = true;                                        /* armed, but the radio's TX inhibit is on */
    send(&T, 2, 0, lsf, 30);
    status(&T, "v2", "refused_inhibit");
    RS.inhibit = false;
    make_lsf(lsf, me, 5, 0x08);                               /* encryption bits */
    send(&T, 2, 0, lsf, 30);
    status(&T, "v2", "refused_encrypted");
    make_lsf(lsf, me, 5, 0);
    send(&T, 2, 0, lsf, 30);
    frames(&T, 0, 3, false);
    status(&T, "v2", "streaming");
    frames(&T, 3, 2, true);                                   /* EOS taken: the TNC is idle, the radio drains */
    status(&T, "v2", "draining");
    send(&T, 2, 0, lsf, 30);                                  /* too early: the previous one is still on air */
    status(&T, "v2", "refused_still_on_air");
    radio_drained(true);
    R.now += 20; m17_tnc_poll(&T);
    status(&T, "v2", "sent");

    /* zero-filled frames during the stream */
    send(&T, 2, 0, lsf, 30);
    frames(&T, 0, 4, true);
    RS.zero_fill += 2;
    radio_drained(true);
    R.now += 20; m17_tnc_poll(&T);
    status(&T, "v2", "sent_zero_fill");

    /* the host stops sending: the 80 ms watchdog (polled every 20 ms) */
    send(&T, 2, 0, lsf, 30);
    frames(&T, 0, 3, false);
    for (int i = 0; i < 6; i++) { R.now += 20; m17_tnc_poll(&T); }
    status(&T, "v2", "underrun");

    /* the radio's stream queue is full: result_seq moves, last_result does not */
    radio_drained(true);
    send(&T, 2, 0, lsf, 30);
    frames(&T, 0, 2, false);
    R.modem_full = true;
    frames(&T, 2, 1, false);
    R.modem_full = false;
    status(&T, "v2", "queue_full");
    ctl(&T, M17L_OP_ABORT);
    R.out_len = 0;
    status(&T, "v2", "aborted");

    /* the radio ends the stream early with its own refusal (busy channel) */
    radio_drained(true);
    send(&T, 2, 0, lsf, 30);
    frames(&T, 0, 2, false);
    RS.busy = false; RS.ended_well = false; RS.deny = M17_TNC_REFUSE_BUSY_CHANNEL;
    R.now += 20; m17_tnc_poll(&T);
    status(&T, "v2", "radio_refused_busy");
    RS.deny = 0;

    /* result_seq wraps after 256 results */
    for (int i = 0; i < 300; i++) { make_lsf(lsf, me, 5, 0x08); send(&T, 2, 0, lsf, 30); }
    status(&T, "v2", "after_300_refusals");

    /* a radio without radio_status: the TNC reports what it knows, the rest unknown */
    boot(true, false, me);
    arm(&T);
    status(&T, "v2_no_radio", "idle");
    make_lsf(lsf, me, 5, 0);
    send(&T, 2, 0, lsf, 30);
    frames(&T, 0, 3, true);
    status(&T, "v2_no_radio", "handed_off");

    /* S2-B (Phase 9): result ownership with status v3. A stream drains while a packet is queued and another
     * packet is refused; a queue-full frame during the stream; the stream's own result stays its own */
    boot(true, true, me);
    arm(&T);
    status(&T, "v3_owner", "idle");
    make_lsf(lsf, me, 5, 0);
    send(&T, 2, 0, lsf, 30);
    frames(&T, 0, 2, false);
    R.modem_full = true;
    frames(&T, 2, 1, false);
    R.modem_full = false;
    status(&T, "v3_owner", "stream_queue_full");
    frames(&T, 3, 2, true);
    status(&T, "v3_owner", "draining");
    send(&T, 0, 0, (const uint8_t *)"hi", 2);                 /* a packet while the stream drains */
    status(&T, "v3_owner", "packet_during_drain");
    radio_drained(true);
    R.now += 20; m17_tnc_poll(&T);
    status(&T, "v3_owner", "stream_sent");
    RS.inhibit = true;                                        /* a packet refused after the stream's result */
    send(&T, 0, 0, (const uint8_t *)"hi", 2);
    RS.inhibit = false;
    status(&T, "v3_owner", "packet_refused_after");

    /* restart: a fresh TNC, counters from zero */
    boot(true, true, me);
    status(&T, "v2", "after_restart");
    return 0;
}
