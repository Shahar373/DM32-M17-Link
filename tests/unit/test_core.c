/* SPDX-License-Identifier: MIT
 * Unit tests for M17Link Core using values printed in the M17 2.2.0 spec
 * and round trips. Independent of the conformance vectors. */
#include "m17link/m17.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); } } while (0)

static uint32_t rng = 12345;
static uint32_t rnd(void) { rng = rng * 1103515245u + 12345u; return rng >> 8; }

static void test_crc(void)
{
    CHECK(m17_crc16((const uint8_t *)"", 0) == 0xFFFF);
    CHECK(m17_crc16((const uint8_t *)"A", 1) == 0x206E);
    CHECK(m17_crc16((const uint8_t *)"123456789", 9) == 0x772B);
    uint8_t all[256];
    for (int i = 0; i < 256; i++) all[i] = (uint8_t)i;
    CHECK(m17_crc16(all, 256) == 0x1C31);
}

static void test_addr(void)
{
    uint64_t a; char s[16];
    CHECK(m17_addr_encode("AB1CD", &a) == 0 && a == 0x9fdd51);
    CHECK(m17_addr_encode("ab1cd", &a) == 0 && a == 0x9fdd51);
    CHECK(m17_addr_encode("A", &a) == 0 && a == 1);
    CHECK(m17_addr_encode(".........", &a) == 0 && a == 0xEE6B27FFFFFFULL);
    CHECK(m17_addr_encode("@ALL", &a) == 0 && a == 0xFFFFFFFFFFFFULL);
    CHECK(m17_addr_encode("#A", &a) == 0 && a == 0xEE6B28000001ULL);
    CHECK(m17_addr_encode("   ", &a) != 0);
    CHECK(m17_addr_encode("TOOLONGCALL", &a) != 0);
    CHECK(m17_addr_encode("AB_CD", &a) != 0);
    CHECK(m17_addr_decode(0x9fdd51, s, sizeof s) == M17_ADDR_STANDARD && strcmp(s, "AB1CD") == 0);
    CHECK(m17_addr_decode(0xEE6B28000001ULL, s, sizeof s) == M17_ADDR_HASH && strcmp(s, "#A") == 0);
    CHECK(m17_addr_decode(0, s, sizeof s) == M17_ADDR_RESERVED);
    CHECK(m17_addr_decode(0xF46109000000ULL, s, sizeof s) == M17_ADDR_EXTENDED);
}

static void test_golay(void)
{
    for (int d = 0; d < 4096; d += 7) {
        uint32_t cw = m17_golay24_encode((uint16_t)d);
        int e;
        CHECK(m17_golay24_decode(cw, &e) == d && e == 0);
        uint32_t bad = cw ^ (1u << (rnd() % 24)) ^ (1u << 3) ^ (1u << 20);
        uint16_t r = m17_golay24_decode(bad, &e);
        CHECK(e >= 0 && e <= 3 && r == d);
    }
    int e;
    m17_golay24_decode(m17_golay24_encode(5) ^ 0xF, &e);
    CHECK(e == -1);
}

static void test_prbs(void)
{
    m17_prbs9_t p; m17_prbs9_init(&p);
    uint32_t v = 0;
    for (int i = 0; i < 32; i++) v = (v << 1) | m17_prbs9_next(&p);
    CHECK(v == 0x08C272ACu);
}

static void soft_from_frame(const uint8_t frame[384], uint16_t soft[368], int flips)
{
    uint8_t f[384]; memcpy(f, frame, 384);
    for (int i = 0; i < flips; i++) f[16 + rnd() % 368] ^= 1;
    m17_frame_bits_to_soft(f, soft);
}

static void test_frames(void)
{
    m17_lsf_t l = {0};
    m17_addr_encode("ECHO", &l.dst);
    m17_addr_encode("4X1TEST", &l.src);
    m17_type_t t = { .stream = true, .data_type = M17_TYPE_DT_VOICE, .can = 3 };
    l.type = m17_type_pack(&t);
    uint8_t lsf[30], frame[384], back[30]; uint16_t soft[368];
    m17_lsf_to_bytes(&l, lsf);
    m17_encode_lsf(lsf, frame, NULL);
    CHECK((frame[0] << 1 | frame[1]) == 1); /* 0x55F7 starts with 01 */
    for (int flips = 0; flips <= 6; flips += 3) {
        soft_from_frame(frame, soft, flips);
        m17_fec_stats_t fs;
        CHECK(m17_decode_lsf(soft, back, &fs));
        CHECK(memcmp(back, lsf, 30) == 0);
        CHECK(fs.corrected_bits == flips || flips == 0 || fs.corrected_bits <= flips);
    }
    m17_type_t t2; m17_type_unpack(l.type, &t2);
    CHECK(t2.stream && t2.data_type == 2 && t2.can == 3);

    uint8_t lich[6], pl[16];
    for (int i = 0; i < 16; i++) pl[i] = (uint8_t)(i * 17);
    for (uint8_t c = 0; c < 6; c++) {
        m17_lich_from_lsf(lsf, c, lich);
        m17_encode_stream(lich, (uint16_t)(c | (c == 5 ? 0x8000 : 0)), pl, frame, NULL);
        soft_from_frame(frame, soft, 4);
        m17_stream_frame_t sf;
        m17_decode_stream(soft, &sf);
        CHECK(sf.lich_ok && sf.lich_cnt == c && memcmp(sf.lich, lich, 6) == 0);
        CHECK(memcmp(sf.payload, pl, 16) == 0 && (sf.fn & 0x7FFF) == c);
    }

    const char *msg = "\x05Hello from DM32-M17-Link, packet mode round trip test. 0123456789";
    size_t len = strlen(msg) + 1;
    uint8_t chunks[33][25]; bool eof[33]; uint8_t cnt[33];
    int nf = m17_packet_split((const uint8_t *)msg, len, chunks, eof, cnt);
    CHECK(nf == (int)((len + 2 + 24) / 25));
    m17_packet_rx_t rx; m17_packet_rx_reset(&rx);
    for (int i = 0; i < nf; i++) {
        m17_encode_packet_frame(chunks[i], eof[i], cnt[i], frame, NULL);
        soft_from_frame(frame, soft, 3);
        m17_packet_frame_t pf;
        m17_decode_packet_frame(soft, &pf);
        m17_packet_rx_push(&rx, &pf);
    }
    CHECK(rx.complete && rx.crc_ok && m17_packet_rx_data_len(&rx) == len);
    CHECK(memcmp(rx.buf, msg, len) == 0);

    /* BERT through the frame coder and receiver */
    m17_prbs9_t g; m17_prbs9_init(&g);
    m17_bert_rx_t br; m17_bert_rx_init(&br);
    for (int fno = 0; fno < 8; fno++) {
        uint8_t t1[197], out[197];
        for (int i = 0; i < 197; i++) t1[i] = m17_prbs9_next(&g);
        m17_encode_bert_frame(t1, frame, NULL);
        soft_from_frame(frame, soft, 2);
        m17_decode_bert_frame(soft, out, NULL);
        CHECK(memcmp(t1, out, 197) == 0);
        for (int i = 0; i < 197; i++) m17_bert_rx_push(&br, out[i]);
    }
    CHECK(br.synced && br.errors_counted == 0 && br.bits_counted > 1500);
}

static void test_dts(void)
{
    uint8_t b[4]; uint32_t v;
    CHECK(m17_dts_encode(0x80, b) == 2 && b[0] == 0xC2 && b[1] == 0x80);
    CHECK(m17_dts_encode(0x1FFFFF, b) == 4 && b[0] == 0xF7);
    const uint8_t overlong[2] = { 0xC0, 0x80 };
    CHECK(m17_dts_decode(overlong, 2, &v) == -1);
    CHECK(m17_dts_decode((const uint8_t *)"\xF0\x90\x80\x80", 4, &v) == 4 && v == 0x10000);
}

static void test_meta(void)
{
    m17_gnss_t g = { .source = 0, .station_type = 2, .validity = 0xC, .lat_deg = 32.0853, .lon_deg = 34.7818,
                     .alt_m = 40, .bearing = 90, .speed_kmh = 0 }, o;
    uint8_t m[14];
    m17_meta_gnss_encode(&g, m);
    m17_meta_gnss_decode(m, &o);
    CHECK(o.station_type == 2 && o.bearing == 90);
    CHECK(o.lat_deg > 32.085 && o.lat_deg < 32.086 && o.lon_deg > 34.781 && o.lon_deg < 34.782);
    m17_meta_text_t t; m17_meta_text_reset(&t);
    uint8_t blk[14] = { 0x11, 'H', 'i', ' ', ' ', ' ', ' ', ' ', ' ', ' ', ' ', ' ', ' ', ' ' };
    CHECK(m17_meta_text_push(&t, blk) && strcmp(t.text, "Hi") == 0);
}

int main(void)
{
    test_crc(); test_addr(); test_golay(); test_prbs(); test_frames(); test_dts(); test_meta();
    printf("%d checks, %d failures\n", checks, fails);
    return fails ? 1 : 0;
}
