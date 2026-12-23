/* SPDX-License-Identifier: MIT */
/* FP3 review fuzz: received packets, voice data slots and saved images into the real apps service, each input in its own
 * heap block so that a read past its end is caught. HOST only. */
#include "m17l_apps.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint64_t x = 88172645463325252ull;
static uint32_t rnd(uint32_t n) { x ^= x << 13; x ^= x >> 7; x ^= x << 17; return (uint32_t)(x >> 20) % n; }
static uint32_t T, tok, last; static bool have; static unsigned long tx, bad;
#define ME 0x1111ull
#define PEER 0x2222ull
static uint32_t s(void *c, uint64_t d, uint8_t t, const uint8_t *b, size_t n)
{ (void)c; (void)t; uint8_t v = 0; for (size_t i = 0; i < n; i++) v ^= b[i]; if (n > 200 || d == 0) bad++; if (have) return 0; last = ++tok + (v & 0); have = true; tx++; return last; }
static bool res(void *c, uint32_t *t, bool *ok) { (void)c; if (!have) return false; have = false; *t = last; *ok = rnd(4) != 0; return true; }
static uint64_t own(void *c) { (void)c; return ME; }
static uint32_t now(void *c) { (void)c; return T; }
static uint32_t cx = 1; static uint32_t ctx(void *c) { (void)c; return cx; }
static m17l_apps_t A;

int main(int argc, char **argv)
{
    unsigned long n = strtoul(argv[1], NULL, 0);
    x ^= strtoull(argc > 2 ? argv[2] : "1", NULL, 0) * 0x9E3779B97F4A7C15ull;
    m17l_apps_ops_t o = {.send_packet = s, .packet_result = res, .own = own, .now_ms = now, .context = ctx};
    m17l_apps_init(&A, &o);
    A.msgr.set.receipts = true;
    m17l_apps_rc23_set_cfg(&A, &(m17l_rcfg_t){.sharing = 1, .gateway = PEER, .loc_format = 1, .mode = 1, .fixed_s = 30, .stationary_s = 300,
        .walking_s = 60, .vehicle_s = 30, .event_min_s = 30, .devtel_s = 300});
    static uint8_t img[M17L_MSGR_IMG_MAX + 64];
    size_t ni = 0;
    for (unsigned long i = 0; i < n; i++) {
        T += rnd(60);
        if (rnd(3000) == 0) T += 700000u;
        uint32_t k = rnd(20);
        if (k < 14) {                                   /* a packet: random, or a well-formed envelope with random fields */
            size_t len = rnd(8) ? rnd(120) : rnd(830);
            uint8_t *b = malloc(len ? len : 1);
            for (size_t j = 0; j < len; j++) b[j] = (uint8_t)rnd(256);
            uint8_t type = rnd(4) ? 0 : (uint8_t)(rnd(2) ? 5 : rnd(256));
            if (type == 0 && len >= 8 && len <= 112) {
                b[0] = 0xD1; b[1] = (uint8_t)rnd(13); b[2] = (uint8_t)(rnd(3) ? 0 : rnd(4));
                size_t h = b[2] & 2 ? 12 : 6;
                if (len >= h + 2) {
                    if (b[2] & 2) for (int j = 0; j < 6; j++) b[5 + j] = (uint8_t)(ME >> (40 - 8 * j));
                    b[h - 1] = (uint8_t)(len - h - 2);
                    if (rnd(3) == 0 && len > h + 2) b[h] &= 0x3F;
                    uint16_t c = m17l_vd_crc(b, len - 2); b[len - 2] = (uint8_t)(c >> 8); b[len - 1] = (uint8_t)c;
                }
            } else if (type == 5 && len > 1) { for (size_t j = 0; j + 1 < len; j++) b[j] = (uint8_t)(rnd(6) ? 32 + rnd(90) : rnd(256)); if (rnd(4)) b[len - 1] = 0; }
            m17l_apps_rx_packet(&A, rnd(3) ? PEER : rnd(1000), rnd(3) ? ME : rnd(2) ? 0xFFFFFFFFFFFFull : 77, type, b, len);
            free(b);
        } else if (k < 17) {
            uint8_t v[8]; for (int j = 0; j < 8; j++) v[j] = (uint8_t)rnd(256);
            if (rnd(2)) v[0] = (uint8_t)(0x80 | rnd(64));
            m17l_apps_rx_slot(&A, PEER, ME, rnd(9) ? v : NULL);
        } else if (k == 17) {
            m17l_msgr_send_text(&A.msgr, rnd(4) ? PEER : 0xFFFFFFFFFFFFull, "fuzz", M17L_VIA_PACKET);
            if (rnd(50) == 0) cx++;
        } else if (k == 18 && rnd(20) == 0) {           /* a saved image, whole, cut or damaged */
            ni = m17l_msgr_save(&A.msgr, img, sizeof img);
            if (ni == 0 || ni > M17L_MSGR_IMG_MAX) bad++;
            size_t cut = rnd(2) ? ni : rnd((uint32_t)ni + 1);
            uint8_t *b = malloc(cut ? cut : 1); memcpy(b, img, cut);
            for (uint32_t j = rnd(4); j && cut; j--) b[rnd((uint32_t)cut)] ^= (uint8_t)(1u << rnd(8));
            bool changed = cut != ni || memcmp(b, img, ni) != 0;
            static m17l_msgr_t M; M = A.msgr;
            if (m17l_msgr_load(&M, b, cut) && changed) bad++;       /* the CRC-32 must refuse it */
            free(b);
        } else m17l_apps_poll(&A);
        if (A.msgr.n_inbox > M17L_MSGR_INBOX || A.msgr.n_sent > M17L_MSGR_SENT) bad++;
        for (unsigned j = 0; j < A.msgr.n_inbox; j++) if (!memchr(A.msgr.inbox[j].text, 0, sizeof A.msgr.inbox[j].text)) bad++;
    }
    printf("tx=%lu inbox=%u acks=%lu bad=%lu\n", tx, A.msgr.n_inbox, (unsigned long)A.msgr.rel.acks_tx, bad);
    return bad != 0;
}
