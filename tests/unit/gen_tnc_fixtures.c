/* SPDX-License-Identifier: MIT */
/*
 * Fixtures for hosts (Session 1): the firmware TNC's own GET_INFO and GET_STATUS answers, serialized, for the status
 * extension (CR-003..006, docs/protocol/KISS_INTERFACE.md 2.1). The TNC code is the radio's; the radio around it is
 * faked, so these are SIMULATION fixtures, not radio captures. ctest checks the committed file
 * tests/fixtures/tnc_status_fixtures.json against this program's output.
 */
#include "m17_tnc.h"

#include <stdio.h>
#include <string.h>

static uint32_t now;
static uint8_t out[4096];
static size_t out_len;
static m17_tnc_radio_t RS;

static uint32_t now_ms(void *c) { (void)c; return now; }
static void host_write(void *c, const uint8_t *d, size_t n)
{
    (void)c;
    if (out_len + n <= sizeof out) { memcpy(out + out_len, d, n); out_len += n; }
}
static bool tx_packet(void *c, const uint8_t lsf[30], const uint8_t *h, size_t nh, const uint8_t *d, size_t n)
{ (void)c; (void)lsf; (void)h; (void)nh; (void)d; (void)n; return true; }
static bool tx_begin(void *c, const uint8_t lsf[30]) { (void)c; (void)lsf; RS.busy = true; return true; }
static bool tx_frame(void *c, uint16_t fn, bool eos, const uint8_t p[16]) { (void)c; (void)fn; (void)eos; (void)p; return true; }
static void tx_end(void *c, bool aborted) { (void)c; (void)aborted; }
static bool confirmed(void *c) { (void)c; return true; }
static void radio_status(void *c, m17_tnc_radio_t *o) { (void)c; *o = RS; }

static const m17_tnc_hal_t HAL = {now_ms, host_write, tx_packet, tx_begin, tx_frame, tx_end, confirmed, NULL, NULL,
                                  radio_status, NULL, NULL, NULL};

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
    static uint8_t buf[KISS_ENCODED_MAX(200)];
    m17_tnc_host_bytes(t, buf, kiss_encode(port, cmd, p, n, buf, sizeof buf));
}

static void ctl(m17_tnc_t *t, uint8_t op)
{
    uint8_t b[16];
    send(t, 0, KISS_CMD_SETHARDWARE, b, m17l_ctl_build(op, 1, NULL, 0, b, sizeof b));
}

static void lsf_stream(uint8_t lsf[30], uint64_t src)
{
    memset(lsf, 0, 30);
    memset(lsf, 0xFF, 6);
    for (int i = 0; i < 6; i++) lsf[6 + i] = (uint8_t)(src >> (40 - 8 * i));
    lsf[12] = (uint8_t)(5u >> 1);       /* CAN 5: bits 7..10 of the type field */
    lsf[13] = (uint8_t)(((5u & 1u) << 7) | 0x03);   /* stream, data type 1 */
    uint16_t c = m17kiss_crc16(lsf, 28);
    lsf[28] = (uint8_t)(c >> 8);
    lsf[29] = (uint8_t)c;
}

static void stream(m17_tnc_t *t, const uint8_t lsf[30], int frames)
{
    uint8_t fb[26];
    m17kiss_stream_frame_t f;
    memset(&f, 0, sizeof f);
    send(t, 2, 0, lsf, 30);
    for (int i = 0; i < frames; i++) {
        f.fn = (uint16_t)i;
        f.eos = i == frames - 1;
        now += 40;
        m17kiss_stream_frame_pack(&f, fb);
        send(t, 2, 0, fb, 26);
    }
}

static void hex(const uint8_t *p, size_t n)
{
    for (size_t i = 0; i < n; i++) printf("%02x", p[i]);
}

static int first;

/* Ask op, print the answer (one KISS frame) as a case */
static void emit(m17_tnc_t *t, const char *name, const char *what, uint8_t op)
{
    out_len = 0;
    ctl(t, op);
    kiss_decoder_t d;
    kiss_decoder_init(&d);
    size_t used = 0;
    if (kiss_decoder_feed(&d, out, out_len, &used) != KISS_DEC_FRAME) {
        fprintf(stderr, "%s: no answer\n", name);
        return;
    }
    printf("%s    {\"name\": \"%s\", \"what\": \"%s\", \"opcode\": %u,\n", first ? "" : ",\n", name, what, op);
    first = 0;
    printf("     \"wire_hex\": \"");
    hex(out, used);
    printf("\",\n     \"args_hex\": \"");
    hex(d.frame + 8, d.frame_len - 8);   /* after the KISS type byte and the control header (M17L, version, op, seq) */
    printf("\"}");
}

int main(void)
{
    static m17_tnc_t T;
    uint64_t me = enc("N0CALL");
    uint8_t lsf[30];
    const uint32_t caps = M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_STREAM | M17L_CAP_TX_PACKET;
    m17_tnc_config_t ext = {me, 5, caps | M17L_CAP_STATUS_EXT, 10, "m17link-fw", "m17link-daily"};
    m17_tnc_config_t v1 = {me, 5, caps, 10, "m17link-fw", "m17link-daily"};
    m17_tnc_hal_t hal_v1 = HAL;
    hal_v1.radio_status = NULL;
    const uint8_t all = M17_TNC_RS_ZERO_FILL | M17_TNC_RS_BUSY | M17_TNC_RS_QUEUE | M17_TNC_RS_INHIBIT | M17_TNC_RS_DENY;

    printf("{\n  \"format\": \"m17link.tnc_fixtures\",\n  \"version\": 1,\n");
    printf("  \"source\": \"tests/unit/gen_tnc_fixtures.c: the firmware TNC on the host with a faked radio. "
           "SIMULATION, not a radio capture\",\n  \"own\": \"N0CALL\",\n  \"can\": 5,\n  \"cases\": [\n");
    first = 1;

    m17_tnc_init(&T, &hal_v1, &v1);
    emit(&T, "info_v1", "a TNC without the status extension", M17L_OP_GET_INFO);
    emit(&T, "status_v1", "27 bytes, no extension", M17L_OP_GET_STATUS);

    memset(&RS, 0, sizeof RS);
    RS.valid = all;
    RS.capacity = 8;
    m17_tnc_init(&T, &HAL, &ext);
    emit(&T, "info_ext", "GET_INFO with info_ext_version 1, CAN 5, own N0CALL", M17L_OP_GET_INFO);
    emit(&T, "status_idle", "extension v2, idle, nothing sent yet", M17L_OP_GET_STATUS);

    lsf_stream(lsf, me);
    send(&T, 2, 0, lsf, 30);
    emit(&T, "status_refused_not_armed", "a stream LSF before arming: refusal 1", M17L_OP_GET_STATUS);

    ctl(&T, M17L_OP_TX_ARM_REQUEST);
    m17_tnc_poll(&T);
    RS.inhibit = true;
    send(&T, 2, 0, lsf, 30);
    emit(&T, "status_inhibit", "TX inhibit on the radio: flag set, refusal 2", M17L_OP_GET_STATUS);
    RS.inhibit = false;

    stream(&T, lsf, 3);
    RS.queued = 3;
    emit(&T, "status_draining", "after the EOS frame: stream_active 0, on_air 1, 3 frames queued", M17L_OP_GET_STATUS);
    send(&T, 2, 0, lsf, 30);
    emit(&T, "status_still_on_air", "a new LSF while the last one drains: refusal 7", M17L_OP_GET_STATUS);

    RS.busy = false;
    RS.queued = 0;
    RS.ended_well = true;
    m17_tnc_poll(&T);
    emit(&T, "status_sent", "the radio aired it to the EOS frame: result 1, tx_completed 1", M17L_OP_GET_STATUS);

    stream(&T, lsf, 2);
    RS.zero_fill = 2;
    RS.busy = false;
    m17_tnc_poll(&T);
    emit(&T, "status_sent_zero_fill", "aired, with 2 zero-filled frames: result 2", M17L_OP_GET_STATUS);

    stream(&T, lsf, 2);
    ctl(&T, M17L_OP_ABORT);
    emit(&T, "status_aborted_in_drain", "ABORT after the EOS frame: result 3", M17L_OP_GET_STATUS);
    RS.busy = false;

    send(&T, 2, 0, lsf, 30);
    RS.busy = false;
    RS.ended_well = false;
    RS.deny = M17_TNC_REFUSE_BUSY_CHANNEL;
    m17_tnc_poll(&T);
    emit(&T, "status_radio_refused", "the radio ended it for a busy channel: result 6, refusal 3", M17L_OP_GET_STATUS);
    RS.deny = 0;

    memset(&RS, 0, sizeof RS);
    RS.valid = M17_TNC_RS_INHIBIT | M17_TNC_RS_DENY;
    RS.inhibit = true;
    m17_tnc_init(&T, &HAL, &ext);
    emit(&T, "status_rx_only", "an RX-only image: zero_fill, queue unknown (0xFFFFFFFF, 0xFF), inhibit set",
         M17L_OP_GET_STATUS);

    printf("\n  ]\n}\n");
    return 0;
}
