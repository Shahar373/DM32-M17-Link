// PR #12 review: random API sequences against m17l_adiag with guard bytes around the pool, encoder/decoder unions as on
// the radio, under ASan/UBSan. HOST, SYNTHETIC.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "m17l_adiag.h"
#define G 64
static struct { c2fx_scratch_t s; union { c2fx_enc_t a; c2x1600_enc_t b; } e; union { c2fx_dec_t a; c2x1600_dec_t b; } d; } mem;
static uint8_t buf[G + 40000 + G];
int main(int argc, char **argv)
{
    unsigned seed = argc > 1 ? (unsigned)atoi(argv[1]) : 1, iters = argc > 2 ? (unsigned)atoi(argv[2]) : 20000;
    srand(seed);
    static m17l_adiag_t a;
    m17l_adiag_codec_t c = {&mem.e.a, &mem.d.a, &mem.e.b, &mem.d.b, &mem.s};
    int16_t pcm[160], raw[160], out[160];
    uint32_t lens[] = {0, 100, 4096, 6144, 8191, 8192, 8616, 12288, 16384, 26624, 40000, 6145, 6143, 1007, 1008, 2015};
    unsigned long calls = 0, plays = 0;
    for (unsigned it = 0; it < iters; it++) {
        uint32_t len = lens[rand() % 16];
        memset(buf, 0xA5, sizeof buf);
        m17l_adiag_init(&a, len ? buf + G : NULL, len, rand() % 8 ? &c : NULL);
        for (int step = 0; step < 400; step++) {
            int op = rand() % 10; calls++;
            switch (op) {
            case 0: m17l_adiag_monitor_start(&a); break;
            case 1: m17l_adiag_record_start(&a, rand() % 3 ? 0 : (uint32_t)(rand() % 12000), (m17l_adiag_kind_t)(rand() % 5)); break;
            case 2: case 3: case 4:
                for (int i = 0; i < 160; i++) { pcm[i] = (int16_t)(rand() % 65536 - 32768) / (1 + rand() % 4); raw[i] = pcm[i]; }
                m17l_adiag_mic_block(&a, rand() % 2 ? raw : NULL, pcm); break;
            case 5: m17l_adiag_record_stop(&a); break;
            case 6: while (m17l_adiag_process_step(&a) > 0) {} break;
            case 7: if (m17l_adiag_play_start(&a, (m17l_adiag_play_t)(rand() % 4)) == 0) { plays++; while (m17l_adiag_play_block(&a, out) > 0) {} } break;
            case 8: if (rand() % 8 == 0) m17l_adiag_cancel(&a); break;
            case 9: { m17l_adiag_status_t st; m17l_adiag_status(&a, &st);
                      if (st.rec_samples > st.cap_samples) { printf("rec > cap\n"); return 1; } } break;
            }
            for (int i = 0; i < G; i++)
                if (buf[i] != 0xA5 || buf[G + len + i] != 0xA5) { printf("GUARD overwritten len=%u it=%u\n", len, it); return 1; }
        }
        /* directed take: every kind, random length up to past the cap, odd and even, then every playback */
        for (int k = 0; k < 4; k++) {
            if (m17l_adiag_record_start(&a, rand() % 2 ? 0 : (uint32_t)(rand() % 11000), (m17l_adiag_kind_t)k) != 0) continue;
            int nb = rand() % 520;
            for (int b = 0; b < nb; b++) {
                for (int i = 0; i < 160; i++) pcm[i] = (int16_t)(12000 * sin((b * 160 + i) * 0.05)) + (int16_t)(rand() % 512 - 256);
                if (m17l_adiag_mic_block(&a, raw, pcm) <= 0) break;
            }
            m17l_adiag_record_stop(&a);
            while (m17l_adiag_process_step(&a) > 0) {}
            for (int w = 0; w < 3; w++) if (m17l_adiag_play_start(&a, (m17l_adiag_play_t)w) == 0) { plays++; while (m17l_adiag_play_block(&a, out) > 0) {} }
            for (int i = 0; i < G; i++)
                if (buf[i] != 0xA5 || buf[G + len + i] != 0xA5) { printf("GUARD overwritten (directed) len=%u k=%d nb=%d\n", len, k, nb); return 1; }
        }
        m17l_adiag_exit(&a);
        for (uint32_t i = 0; i < len; i++) if (buf[G + i]) { printf("pool not wiped\n"); return 1; }
    }
    printf("ok seed=%u iters=%u calls=%lu full plays=%lu\n", seed, iters, calls, plays);
    return 0;
}
