/* SPDX-License-Identifier: MIT */
/* Writes the VD protocol cross-check vectors (tests/vectors/m17l_vd_vectors.json) from the C implementation.
 * ctest compares the output with the committed file; tests/sdk/test_vdata.py checks the Python mirror against it. */
#include "m17l_lt.h"
#include "m17l_vd.h"

#include <stdio.h>
#include <string.h>

static int first = 1;

static void hex(const uint8_t *p, size_t n)
{
    for (size_t i = 0; i < n; i++)
        printf("%02x", p[i]);
}

static void emit(const char *name, const m17l_vd_msg_t *m)
{
    uint8_t enc[M17L_VD_MSG_MAX], slot[M17L_VD_SLOT];
    size_t n = m17l_vd_encode(m, enc);
    m17l_vd_tx_t tx;

    printf("%s\n  {\"name\": \"%s\", \"type\": %u, \"flags\": %u, \"id\": %u, \"dst\": %llu, \"body\": \"", first ? "" : ",",
           name, m->type, m->flags, m->id, (unsigned long long)m->dst);
    first = 0;
    hex(m->body, m->len);
    printf("\", \"encoded\": \"");
    hex(enc, n);
    printf("\", \"slots\": [");
    m17l_vd_tx_init(&tx);
    m17l_vd_tx_push(&tx, enc, n, 1);
    int k = 0;
    while (m17l_vd_tx_slot(&tx, slot)) {
        printf("%s\"", k++ ? ", " : "");
        hex(slot, sizeof slot);
        printf("\"");
    }
    printf("]}");
}

int main(void)
{
    m17l_vd_msg_t m;

    printf("{\"crc_123456789\": %u, \"vectors\": [", m17l_vd_crc((const uint8_t *)"123456789", 9));
    memset(&m, 0, sizeof m);
    m17l_vd_set_text(&m, "CQ CQ de N0CALL");
    m.id = 1;
    emit("text", &m);

    memset(&m, 0, sizeof m);
    m17l_vd_set_text(&m, "\xD7\xA9\xD7\x9C\xD7\x95\xD7\x9D 73");
    m.id = 0xABCD;
    m.flags = M17L_VD_F_ACKREQ | M17L_VD_F_DST;
    m.dst = 0x000000654321ull;
    emit("text_utf8_dst_ackreq", &m);

    memset(&m, 0, sizeof m);
    m17l_vd_location_t l = {321234567, 348765432, -12, 1};
    m17l_vd_set_location(&m, &l);
    m.id = 7;
    emit("location", &m);

    memset(&m, 0, sizeof m);
    m17l_vd_battery_t b = {7412, 63, 1};
    m17l_vd_set_battery(&m, &b);
    m.id = 8;
    emit("battery", &m);

    memset(&m, 0, sizeof m);
    m17l_vd_set_status(&m, 3, "QRV 145.500");
    m.id = 9;
    emit("status", &m);

    memset(&m, 0, sizeof m);
    uint8_t ch[2] = {1, 200};
    int32_t v[2] = {-42, 123456789};
    m17l_vd_set_telemetry(&m, ch, v, 2);
    m.id = 10;
    emit("telemetry", &m);

    memset(&m, 0, sizeof m);
    m17l_vd_set_ack(&m, 0xABCD, M17L_VD_ACK_OK);
    m.id = 11;
    m.flags = M17L_VD_F_DST;
    m.dst = 0x000000123456ull;
    emit("ack", &m);

    m17l_lt_build(&m, 5, 123456, 16);
    emit("linktest", &m);
    printf("\n]}\n");
    return 0;
}
