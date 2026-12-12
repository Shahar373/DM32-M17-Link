/* SPDX-License-Identifier: MIT */
#include "m17link/kiss.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

static uint32_t rng = 12345;
static uint32_t rnd(void) { rng = rng * 1664525u + 1013904223u; return rng >> 8; }

/* decode everything in buf, collecting frames into out (concatenated with lengths) */
static int decode_all(kiss_decoder_t *d, const uint8_t *buf, size_t n, uint8_t frames[][KISS_MAX_FRAME], size_t *lens, int max)
{
    int k = 0;
    size_t off = 0;
    while (off < n) {
        size_t used = 0;
        if (kiss_decoder_feed(d, buf + off, n - off, &used) == KISS_DEC_FRAME && k < max) {
            memcpy(frames[k], d->frame, d->frame_len);
            lens[k++] = d->frame_len;
        }
        off += used;
    }
    return k;
}

static uint8_t frames[8][KISS_MAX_FRAME];
static size_t lens[8];

static void test_escape_roundtrip(void)
{
    uint8_t payload[300], enc[KISS_ENCODED_MAX(300)];
    for (int trial = 0; trial < 200; trial++) {
        size_t len = rnd() % 300;
        for (size_t i = 0; i < len; i++) {
            uint32_t r = rnd() % 4;
            payload[i] = r == 0 ? KISS_FEND : r == 1 ? KISS_FESC : (uint8_t)rnd();
        }
        size_t n = kiss_encode(2, 0, payload, len, enc, sizeof enc);
        CHECK(n >= len + 3);
        /* no raw FEND inside */
        int fends = 0;
        for (size_t i = 0; i < n; i++) fends += enc[i] == KISS_FEND;
        CHECK(fends == 2);
        kiss_decoder_t d; kiss_decoder_init(&d);
        /* feed in random-sized chunks */
        size_t off = 0; int got = 0;
        while (off < n) {
            size_t chunk = 1 + rnd() % 7, used = 0;
            if (chunk > n - off) chunk = n - off;
            if (kiss_decoder_feed(&d, enc + off, chunk, &used) == KISS_DEC_FRAME) {
                got++;
                CHECK(d.frame_len == len + 1);
                CHECK(d.frame[0] == 0x20);
                CHECK(memcmp(d.frame + 1, payload, len) == 0);
            }
            off += used;
        }
        CHECK(got == 1);
    }
    /* known vector */
    uint8_t p[] = {0x01, KISS_FEND, KISS_FESC, 0x02};
    uint8_t want[] = {0xC0, 0x10, 0x01, 0xDB, 0xDC, 0xDB, 0xDD, 0x02, 0xC0};
    size_t n = kiss_encode(1, 0, p, 4, enc, sizeof enc);
    CHECK(n == sizeof want && memcmp(enc, want, n) == 0);
    /* type byte escaping for port 0xC */
    n = kiss_encode(0xC, 0, p, 0, enc, sizeof enc);
    CHECK(n == 4 && enc[1] == KISS_FESC && enc[2] == KISS_TFEND);
    CHECK(kiss_encode(16, 0, p, 1, enc, sizeof enc) == 0);
    CHECK(kiss_encode(0, 0, p, 4, enc, 5) == 0); /* too small */
}

static void test_malformed(void)
{
    kiss_decoder_t d; kiss_decoder_init(&d);
    /* noise, empty frames, bad escape, truncated frame, then a good frame */
    uint8_t s[] = {0x11, 0x22, 0xC0, 0xC0, 0xC0, 0x00, 0xDB, 0x41, 0x42, 0xC0,
                   0x00, 0x01, 0xDB, 0xC0, 0x00, 0x55, 0xC0};
    int k = decode_all(&d, s, sizeof s, frames, lens, 8);
    CHECK(k == 1);
    CHECK(lens[0] == 2 && frames[0][0] == 0x00 && frames[0][1] == 0x55);
    CHECK(d.stats.noise_bytes == 2);
    CHECK(d.stats.empty == 2);
    CHECK(d.stats.bad_escape == 2);

    /* overflow: a frame longer than KISS_MAX_FRAME is dropped, next one survives */
    kiss_decoder_init(&d);
    static uint8_t big[KISS_MAX_FRAME + 100];
    big[0] = 0xC0;
    for (size_t i = 1; i < sizeof big - 1; i++) big[i] = 0x33;
    big[sizeof big - 1] = 0xC0;
    k = decode_all(&d, big, sizeof big, frames, lens, 8);
    CHECK(k == 0 && d.stats.overflow == 1);
    uint8_t ok[] = {0x00, 0x09, 0xC0};
    k = decode_all(&d, ok, sizeof ok, frames, lens, 8);
    CHECK(k == 1 && lens[0] == 2);
    /* exactly KISS_MAX_FRAME is accepted */
    kiss_decoder_init(&d);
    static uint8_t exact[KISS_MAX_FRAME + 2];
    exact[0] = 0xC0; memset(exact + 1, 0x44, KISS_MAX_FRAME); exact[KISS_MAX_FRAME + 1] = 0xC0;
    k = decode_all(&d, exact, sizeof exact, frames, lens, 8);
    CHECK(k == 1 && lens[0] == KISS_MAX_FRAME);
}

static void test_fuzz(void)
{
    /* random garbage must never crash or exceed bounds; run under ASan in CI */
    static uint8_t junk[200000];
    for (size_t i = 0; i < sizeof junk; i++) {
        uint32_t r = rnd() % 16;
        junk[i] = r == 0 ? KISS_FEND : r == 1 ? KISS_FESC : r == 2 ? KISS_TFEND : (uint8_t)rnd();
    }
    kiss_decoder_t d; kiss_decoder_init(&d);
    size_t off = 0, total = 0;
    while (off < sizeof junk) {
        size_t used = 0;
        if (kiss_decoder_feed(&d, junk + off, sizeof junk - off, &used) == KISS_DEC_FRAME) {
            CHECK(d.frame_len > 0 && d.frame_len <= KISS_MAX_FRAME);
            total++;
        }
        CHECK(used > 0);
        off += used;
    }
    CHECK(total == d.stats.frames);
    m17kiss_stream_frame_t f;
    for (int i = 0; i < 10000; i++) {
        uint8_t b[30]; for (int j = 0; j < 30; j++) b[j] = (uint8_t)rnd();
        (void)m17kiss_stream_frame_parse(b, rnd() % 31, &f);
        m17l_ctl_t c; (void)m17l_ctl_parse(b, rnd() % 31, &c);
    }
}

static void test_m17(void)
{
    /* CRC check value from the M17 spec: "123456789" -> 0x772B, empty -> 0xFFFF */
    CHECK(m17kiss_crc16((const uint8_t *)"123456789", 9) == 0x772B);
    CHECK(m17kiss_crc16(NULL, 0) == 0xFFFF);
    uint8_t lsf[30] = {0};
    memset(lsf, 0xFF, 6); lsf[11] = 0x5F; lsf[13] = 0x05;
    uint16_t c = m17kiss_crc16(lsf, 28); lsf[28] = c >> 8; lsf[29] = (uint8_t)c;
    CHECK(m17kiss_lsf_valid(lsf, 30));
    CHECK(m17kiss_lsf_is_stream(lsf));
    CHECK(!m17kiss_lsf_valid(lsf, 29));
    lsf[3] ^= 1; CHECK(!m17kiss_lsf_valid(lsf, 30)); lsf[3] ^= 1;

    m17kiss_stream_frame_t f = {0}, g;
    memcpy(f.lich, lsf + 10, 5); f.lich_cnt = 2; f.fn = 0x7FFF; f.eos = true;
    for (int i = 0; i < 16; i++) f.payload[i] = (uint8_t)(i * 7);
    uint8_t b[26];
    m17kiss_stream_frame_pack(&f, b);
    CHECK(b[5] == 0x40 && b[6] == 0xFF && b[7] == 0xFF);
    CHECK(m17kiss_stream_frame_parse(b, 26, &g));
    CHECK(g.crc_present && g.crc_ok && g.eos && g.fn == 0x7FFF && g.lich_cnt == 2);
    CHECK(memcmp(g.payload, f.payload, 16) == 0 && memcmp(g.lich, f.lich, 5) == 0);
    b[10] ^= 0x80;
    CHECK(m17kiss_stream_frame_parse(b, 26, &g) && !g.crc_ok);
    CHECK(m17kiss_stream_frame_parse(b, 24, &g) && !g.crc_present);
    CHECK(!m17kiss_stream_frame_parse(b, 25, &g));
    b[5] = 0xC0; CHECK(!m17kiss_stream_frame_parse(b, 26, &g)); /* cnt 6 */
    b[5] = 0x41; CHECK(!m17kiss_stream_frame_parse(b, 26, &g)); /* reserved bit */
}

static void test_ctl(void)
{
    uint8_t buf[64], args[3] = {1, 2, 3};
    size_t n = m17l_ctl_build(M17L_OP_PING, 9, args, 3, buf, sizeof buf);
    CHECK(n == 10 && memcmp(buf, "M17L", 4) == 0);
    m17l_ctl_t c;
    CHECK(m17l_ctl_parse(buf, n, &c));
    CHECK(c.version == 1 && c.opcode == M17L_OP_PING && c.seq == 9 && c.args_len == 3 && c.args[2] == 3);
    buf[0] = 'X'; CHECK(!m17l_ctl_parse(buf, n, &c));
    CHECK(!m17l_ctl_parse(buf, 6, &c));
    CHECK(m17l_ctl_build(1, 0, args, 3, buf, 9) == 0);
}

int main(void)
{
    test_escape_roundtrip();
    test_malformed();
    test_fuzz();
    test_m17();
    test_ctl();
    printf("kiss: %d checks, %d failures\n", checks, fails);
    return fails ? 1 : 0;
}
