/* SPDX-License-Identifier: MIT */
/*
 * End-to-end voice+data test, SIMULATION ONLY (docs/development/E2E_VOICE_DATA.md).
 *
 *   station A: the firmware's application service (firmware/apps, the code the radio runs) composes a message
 *     -> m17l_apps_tx_data fills the 8-byte data half of each 40 ms frame, as the radio's audio callback does
 *     -> Codec 2 1600 (reference libcodec2) encodes synthetic speech into the voice half
 *     -> M17 stream (LSF, LICH, FEC) -> 4FSK baseband -> FM IQ at 240 kS/s with a carrier offset and noise
 *   channel: an external receiver command, independent of M17Link Core (tools/e2e/indep_rx.py: numpy FM
 *     demodulator written separately + SP5WWP's m17-decoder-sym / m17-packet-decode in their own processes)
 *   station B: the received payloads -> m17l_apps_rx_slot / _rx_packet (the firmware's receive path) -> inbox;
 *     the voice half -> Codec 2 1600 decode -> PCM
 *
 * And back: B's receipts ride on B's own voice transmission to A. Scenarios: clean, a lost frame, a corrupted data
 * half, fragmentation, duplicates, packets (SMS and VD), receipts, a saturated data queue.
 *
 * Nothing here touches a radio, RF or hardware. Passing shows that the pieces agree with each other and with an
 * independent decoder on synthetic signals; it is not RF interoperability.
 *
 * usage: m17l_e2e --rx "CMD" [--work DIR] [--json FILE] [--cnr DB]
 *   CMD is run as: CMD --mode stream|packet --rate R --offset F IQFILE, and prints
 *   "FRAME <fn> <32 hex>" per stream frame and "PACKET <hex: type byte + data + CRC>" per packet.
 */
#define _POSIX_C_SOURCE 200809L
#include "m17l_apps.h"
#include "m17l_msgr.h"
#include "m17l_vd.h"

#include "m17link/m17.h"
#include "m17link/tx.h"
#include "m17link/voice.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define RATE 240000.0
#define OFFSET 5000.0
#define MAXF 400

static const char *rx_cmd, *work = ".";
static double cnr_db = 30.0;
static uint32_t now = 1000;

/* ---------------- a station: the firmware's apps service on fakes ---------------- */
typedef struct {
    const char *name;
    m17l_apps_t apps;
    uint64_t own;
    bool in_tx;
    uint32_t tok;
    bool pending;
    /* packets the radio core would send: transmitted by the harness through the channel */
    int npk;
    uint64_t pk_dst[4];
    uint8_t pk_type[4];
    uint8_t pk_data[4][M17L_APPS_PKT_MAX];
    size_t pk_len[4];
    int notified;
} station_t;

static uint32_t st_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    station_t *s = c;
    if (s->pending || s->npk >= 4 || n > M17L_APPS_PKT_MAX)
        return 0;
    s->pk_dst[s->npk] = dst;
    s->pk_type[s->npk] = type;
    memcpy(s->pk_data[s->npk], d, n);
    s->pk_len[s->npk] = n;
    s->npk++;
    s->pending = true;
    return ++s->tok;
}
static bool st_result(void *c, uint32_t *tok, bool *sent)
{
    station_t *s = c;
    if (!s->pending || s->npk != 0)     /* the result once the harness has put the packet on the air */
        return false;
    s->pending = false;
    *tok = s->tok;
    *sent = true;
    return true;
}
static uint64_t st_own(void *c) { return ((station_t *)c)->own; }
static uint32_t st_now(void *c) { (void)c; return now; }
static bool st_vtx(void *c) { return ((station_t *)c)->in_tx; }
static int16_t st_rssi(void *c) { (void)c; return -95; }
static void st_notify(void *c, const m17l_msg_t *m) { (void)m; ((station_t *)c)->notified++; }
static bool st_bat(void *c, m17l_vd_battery_t *o) { (void)c; o->mv = 7400; o->percent = 80; o->charging = 0; return true; }

static void st_init(station_t *s, const char *name, const char *call)
{
    memset(s, 0, sizeof *s);
    s->name = name;
    if (!m17l_addr_parse(call, &s->own)) {
        printf("bad callsign %s\n", call);
        exit(2);
    }
    uint64_t core = 0;
    CHECK(m17_addr_encode(call, &core) == 0 && core == s->own);    /* both encoders agree */
    m17l_apps_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = st_send;
    o.packet_result = st_result;
    o.own = st_own;
    o.now_ms = st_now;
    o.voice_tx_1600 = st_vtx;
    o.rssi = st_rssi;
    o.notify = st_notify;
    o.battery = st_bat;
    o.ctx = s;
    m17l_apps_init(&s->apps, &o);
}

static void poll2(station_t *a, station_t *b)
{
    m17l_apps_poll(&a->apps);
    m17l_apps_poll(&b->apps);
}

/* ---------------- synthetic speech (deterministic) ---------------- */
static void speech(int frame, int16_t pcm[320])
{
    /* a voiced vowel-like signal whose pitch and formants drift, with pauses: enough for the codec to work on */
    static double ph;
    double f0 = 110.0 + 40.0 * sin(frame * 0.21), amp = (frame % 25) < 20 ? 6000.0 : 300.0;
    for (int i = 0; i < 320; i++) {
        double v = 0;
        for (int h = 1; h <= 12; h++) {
            double f = f0 * h, w = exp(-pow((f - 700.0 - 200.0 * sin(frame * 0.13)) / 400.0, 2)) +
                       0.5 * exp(-pow((f - 1800.0) / 500.0, 2));
            v += w * sin(ph * h);
        }
        ph += 2 * M_PI * f0 / 8000.0;
        pcm[i] = (int16_t)(amp * v / 3.0);
    }
}

/* ---------------- channel: IQ file -> independent receiver ---------------- */
static uint32_t lcg = 7;
static double urand(void) { lcg = lcg * 1664525u + 1013904223u; return ((lcg >> 8) + 0.5) / 16777216.0; }
static double gauss(void) { return sqrt(-2.0 * log(urand())) * cos(2 * M_PI * urand()); }

/* symbols -> IQ file. blank: symbol ranges [b0,b1) replaced by noise only (a frame lost in a fade) */
static void write_iq(const char *path, const int8_t *sym, size_t ns, long b0, long b1)
{
    const int sps = 10, up = (int)(RATE / 48000.0);
    size_t nb = (ns + 8) * (size_t)sps + 4800 * 2;
    float *bb = calloc(nb, sizeof(float));
    m17_modulate_baseband(sym, ns, sps, bb + 4800, nb - 4800);
    size_t ni = nb * (size_t)up;
    float *dev = malloc(ni * sizeof(float)), *iq = malloc(ni * 2 * sizeof(float));
    for (size_t i = 0; i < ni; i++)
        dev[i] = bb[i / (size_t)up];
    double ph = 0.3;
    m17_fm_iq(dev, ni, RATE, OFFSET, &ph, iq);
    double n0 = 1.0 / (pow(10, cnr_db / 10) * 9000.0), sigma = sqrt(n0 * RATE / 2.0);
    for (size_t i = 0; i < ni; i++) {
        long s = ((long)(i / (size_t)up) - 4800) / sps - 4;    /* symbol index */
        double g = (b0 >= 0 && s >= b0 && s < b1) ? 0.0 : 1.0;
        iq[2 * i] = (float)(g * iq[2 * i] + sigma * gauss());
        iq[2 * i + 1] = (float)(g * iq[2 * i + 1] + sigma * gauss());
    }
    FILE *f = fopen(path, "wb");
    if (f == NULL || fwrite(iq, sizeof(float) * 2, ni, f) != ni) {
        printf("cannot write %s\n", path);
        exit(2);
    }
    fclose(f);
    free(bb);
    free(dev);
    free(iq);
}

typedef struct {
    int nframes;
    int fn[MAXF];
    uint8_t pld[MAXF][16];
    int npk;
    uint8_t pk[4][900];
    size_t pk_len[4];
} rx_t;

static int hexval(char c) { return c <= '9' ? c - '0' : (c | 32) - 'a' + 10; }

static void run_rx(const char *mode, const char *iq, rx_t *r)
{
    char cmd[2048];
    snprintf(cmd, sizeof cmd, "%s --mode %s --rate %.0f --offset %.0f %s", rx_cmd, mode, RATE, OFFSET, iq);
    FILE *p = popen(cmd, "r");
    if (p == NULL) {
        printf("cannot run %s\n", cmd);
        exit(2);
    }
    memset(r, 0, sizeof *r);
    char line[4096];
    while (fgets(line, sizeof line, p) != NULL) {
        int fn;
        char hex[3000];
        if (sscanf(line, "FRAME %d %32s", &fn, hex) == 2 && r->nframes < MAXF && strlen(hex) == 32) {
            r->fn[r->nframes] = fn;
            for (int i = 0; i < 16; i++)
                r->pld[r->nframes][i] = (uint8_t)(hexval(hex[2 * i]) * 16 + hexval(hex[2 * i + 1]));
            r->nframes++;
        } else if (sscanf(line, "PACKET %2999s", hex) == 1 && r->npk < 4) {
            size_t n = strlen(hex) / 2;
            for (size_t i = 0; i < n && i < sizeof r->pk[0]; i++)
                r->pk[r->npk][i] = (uint8_t)(hexval(hex[2 * i]) * 16 + hexval(hex[2 * i + 1]));
            r->pk_len[r->npk++] = n;
        }
    }
    if (pclose(p) != 0) {
        printf("receiver failed: %s\n", cmd);
        exit(2);
    }
}

/* ---------------- one voice+data transmission ---------------- */
typedef struct {
    int frames, frames_rx, lost;
    int voice_match, pcm_frames;
    int data_filled;
    double tx_data_max_us;
    bool voice_independent;     /* the voice half equals the encoder's output without data, every frame */
} tx_report_t;

typedef struct {
    int lose;           /* frame index to blank in the IQ (-1 none) */
    int corrupt;        /* frame index whose received data half gets bit errors (-1 none) */
    bool duplicate;     /* feed the received transmission to B twice (a retransmission) */
} tx_opts_t;

static double now_us(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e6 + t.tv_nsec / 1e3;
}

static void voice_tx(station_t *a, station_t *b, uint64_t lsf_dst, int frames, const tx_opts_t *o, tx_report_t *rep)
{
    static uint8_t pl[MAXF][16];
    static int seq;
    memset(rep, 0, sizeof *rep);
    rep->frames = frames;
    rep->voice_independent = true;
    m17_voice_t *enc = m17_voice_new(1600), *enc0 = m17_voice_new(1600), *dec = m17_voice_new(1600);
    a->in_tx = true;
    m17l_apps_poll(&a->apps);
    for (int i = 0; i < frames; i++) {
        int16_t pcm[320];
        uint8_t d8[8], p0[16];
        speech(i, pcm);
        now += 40;
        double t0 = now_us();
        rep->data_filled += m17l_apps_tx_data(&a->apps, d8, now);    /* the audio callback's call */
        double dt = now_us() - t0;
        if (dt > rep->tx_data_max_us)
            rep->tx_data_max_us = dt;
        m17_voice_encode(enc, pcm, d8, pl[i]);
        m17_voice_encode(enc0, pcm, NULL, p0);
        if (memcmp(pl[i], p0, 8) != 0)
            rep->voice_independent = false;
        if (i % 4 == 3)
            m17l_apps_poll(&a->apps);
    }
    a->in_tx = false;

    /* LSF: A -> lsf_dst, stream, voice+data */
    m17_lsf_t l;
    memset(&l, 0, sizeof l);
    l.src = a->own;
    l.dst = lsf_dst;
    m17_type_t t;
    memset(&t, 0, sizeof t);
    t.stream = true;
    t.data_type = M17_TYPE_DT_VOICE_DATA;
    l.type = m17_type_pack(&t);
    uint8_t lsf[M17_LSF_BYTES];
    m17_lsf_to_bytes(&l, lsf);
    size_t cap = (size_t)(frames + 4) * 192 + 1024;
    int8_t *sym = malloc(cap);
    size_t ns = m17_tx_stream_symbols(lsf, &pl[0][0], (size_t)frames, sym, cap);
    CHECK(ns == (size_t)(frames + 3) * 192);
    /* layout: preamble 192, LSF 192, frame k at 384 + 192 k, EoT */
    long b0 = o->lose >= 0 ? 384 + 192L * o->lose : -1;
    char iq[1024];
    snprintf(iq, sizeof iq, "%s/e2e_%02d_%s.cf32", work, ++seq, a->name);
    write_iq(iq, sym, ns, b0, b0 + 192);
    free(sym);

    rx_t r;
    run_rx("stream", iq, &r);
    remove(iq);
    /* by frame number; a frame the independent decoder did not report is lost */
    for (int pass = 0; pass < (o->duplicate ? 2 : 1); pass++) {
        int k = 0;
        m17_voice_reset(dec);
        for (int i = 0; i < frames; i++) {
            while (k < r.nframes && (r.fn[k] & 0x7FFF) < i)
                k++;
            bool got = k < r.nframes && (r.fn[k] & 0x7FFF) == i;
            int16_t pcm[320];
            if (got) {
                uint8_t d[8];
                memcpy(d, r.pld[k] + 8, 8);
                if (i == o->corrupt)
                    d[3] ^= 0x41;
                m17l_apps_rx_slot(&b->apps, a->own, lsf_dst, d);
                int n = m17_voice_decode(dec, r.pld[k], pcm);
                if (pass == 0) {
                    rep->frames_rx++;
                    rep->voice_match += memcmp(r.pld[k], pl[i], 8) == 0;
                    rep->pcm_frames += n == 320;
                }
            } else {
                m17l_apps_rx_slot(&b->apps, a->own, lsf_dst, NULL);
                m17_voice_conceal(dec, pcm);
                if (pass == 0)
                    rep->lost++;
            }
            if (i % 4 == 3)
                m17l_apps_poll(&b->apps);
        }
        now += 1000;            /* the stream's end (M17L_APPS_STREAM_GAP_MS) */
        poll2(a, b);
    }
    m17_voice_free(enc);
    m17_voice_free(enc0);
    m17_voice_free(dec);
}

/* the packets station A's radio core was asked to send: modulate, receive independently, hand to B */
static int packet_tx(station_t *a, station_t *b, int *crc_ok)
{
    int n = 0;
    *crc_ok = 0;
    for (int i = 0; i < a->npk; i++) {
        m17_lsf_t l;
        memset(&l, 0, sizeof l);
        l.src = a->own;
        l.dst = a->pk_dst[i];
        m17_type_t t;
        memset(&t, 0, sizeof t);
        l.type = m17_type_pack(&t);
        uint8_t lsf[M17_LSF_BYTES], data[M17L_APPS_PKT_MAX + 1];
        m17_lsf_to_bytes(&l, lsf);
        data[0] = a->pk_type[i];
        memcpy(data + 1, a->pk_data[i], a->pk_len[i]);
        int8_t sym[20000];
        size_t ns = m17_tx_packet_symbols(lsf, data, a->pk_len[i] + 1, sym, sizeof sym);
        char iq[1024];
        snprintf(iq, sizeof iq, "%s/e2e_pkt_%s_%d.cf32", work, a->name, i);
        write_iq(iq, sym, ns, -1, -1);
        rx_t r;
        run_rx("packet", iq, &r);
        remove(iq);
        for (int k = 0; k < r.npk; k++) {
            /* type + data + CRC-16 (M17: CRC over the packet including the CRC is zero; the decoder checked it) */
            size_t len = r.pk_len[k];
            if (len < 3)
                continue;
            bool same = len - 2 == a->pk_len[i] + 1 && memcmp(r.pk[k], data, len - 2) == 0;
            *crc_ok += same;
            m17l_apps_rx_packet(&b->apps, a->own, a->pk_dst[i], r.pk[k][0], r.pk[k] + 1, len - 3);
            n++;
        }
    }
    a->npk = 0;
    now += 100;
    poll2(a, b);
    return n;
}

/* ---------------- report ---------------- */
static FILE *js;
static void report(const char *name, const tx_report_t *r)
{
    printf("  %-34s frames %3d rx %3d lost %d | voice bits %d/%d exact, PCM %d frames, independent of data %s | "
           "data halves %d, m17l_apps_tx_data max %.1f us (host)\n",
           name, r->frames, r->frames_rx, r->lost, r->voice_match, r->frames_rx, r->pcm_frames,
           r->voice_independent ? "yes" : "NO", r->data_filled, r->tx_data_max_us);
    if (js != NULL)
        fprintf(js, "%s{\"step\":\"%s\",\"frames\":%d,\"frames_rx\":%d,\"lost\":%d,\"voice_match\":%d,"
                "\"pcm_frames\":%d,\"voice_independent\":%s,\"data_filled\":%d,\"tx_data_max_us\":%.2f}",
                ftell(js) > 20 ? ",\n" : "", name, r->frames, r->frames_rx, r->lost, r->voice_match,
                r->pcm_frames, r->voice_independent ? "true" : "false", r->data_filled, r->tx_data_max_us);
}

static const m17l_msg_t *inbox_find(const station_t *s, const char *text)
{
    for (unsigned i = 0; i < s->apps.msgr.n_inbox; i++)
        if (strcmp(m17l_msgr_inbox_at(&s->apps.msgr, i)->text, text) == 0)
            return m17l_msgr_inbox_at(&s->apps.msgr, i);
    return NULL;
}

static unsigned inbox_count(const station_t *s, const char *text)
{
    unsigned n = 0;
    for (unsigned i = 0; i < s->apps.msgr.n_inbox; i++)
        n += strcmp(m17l_msgr_inbox_at(&s->apps.msgr, i)->text, text) == 0;
    return n;
}

int main(int argc, char **argv)
{
    const char *json = NULL;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--rx") && i + 1 < argc)
            rx_cmd = argv[++i];
        else if (!strcmp(argv[i], "--work") && i + 1 < argc)
            work = argv[++i];
        else if (!strcmp(argv[i], "--json") && i + 1 < argc)
            json = argv[++i];
        else if (!strcmp(argv[i], "--cnr") && i + 1 < argc)
            cnr_db = atof(argv[++i]);
        else {
            fprintf(stderr, "usage: m17l_e2e --rx CMD [--work DIR] [--json FILE] [--cnr DB]\n");
            return 2;
        }
    }
    if (rx_cmd == NULL) {
        fprintf(stderr, "m17l_e2e: --rx CMD required (tools/e2e/indep_rx.py --sp5wwp DIR)\n");
        return 2;
    }
    if (m17_voice_load(NULL) != 0) {
        fprintf(stderr, "m17l_e2e: libcodec2 not found (%s): SKIP\n", m17_voice_error());
        return 77;
    }
    if (json != NULL && (js = fopen(json, "w")) != NULL)
        fprintf(js, "{\"label\":\"SIMULATION\",\"steps\":[\n");
    printf("M17Link end-to-end voice+data, SIMULATION (synthetic IQ %.0f kS/s, +%.0f Hz, CNR %.0f dB in 9 kHz; "
           "independent receiver; no RF)\n", RATE / 1000, OFFSET, cnr_db);

    static station_t A, B;
    st_init(&A, "A", "AB1CD");
    st_init(&B, "B", "EF2GH");
    B.apps.msgr.set.receipts = true;
    A.apps.msgr.set.receipts = true;
    tx_report_t r;
    tx_opts_t clean = {-1, -1, false};

    /* 1. A -> B: a short message in A's voice transmission, receipt requested */
    const char *t1 = "Meet at the repeater at 6";
    uint32_t m1 = m17l_msgr_send_text(&A.apps.msgr, B.own, t1, M17L_VIA_VOICE);
    voice_tx(&A, &B, B.own, 50, &clean, &r);
    report("1 A->B voice+data, short text", &r);
    CHECK(r.lost == 0 && r.frames_rx == r.frames && r.voice_match == r.frames && r.pcm_frames == r.frames);
    CHECK(r.voice_independent && r.data_filled > 0);
    const m17l_msg_t *g = inbox_find(&B, t1);
    CHECK(g != NULL && g->peer == A.own && (g->flags & M17L_MSG_F_VOICE) && B.notified >= 1);
    CHECK(m17l_msgr_find(&A.apps.msgr, m1)->state == M17L_MSG_SENT);
    CHECK(m17l_vd_tx_queued(&B.apps.vtx) >= 1);       /* B's receipt waits for B's own transmission */

    /* 2. B -> A: B answers in its own voice transmission; its receipt for message 1 rides along */
    const char *t2 = "OK, see you there";
    m17l_msgr_send_text(&B.apps.msgr, A.own, t2, M17L_VIA_VOICE);
    voice_tx(&B, &A, A.own, 50, &clean, &r);
    report("2 B->A voice+data, reply + receipt", &r);
    CHECK(r.lost == 0 && r.voice_match == r.frames && r.voice_independent);
    CHECK(m17l_msgr_find(&A.apps.msgr, m1)->state == M17L_MSG_DELIVERED);
    CHECK(inbox_find(&A, t2) != NULL);

    /* 3. fragmentation over many frames, one frame lost in the channel (IQ blanked): the repeat delivers */
    const char *t3 = "A longer message needs many 8-byte slots, so it is cut into fragments on the air";
    CHECK(strlen(t3) == 80 && m17l_msgr_send_text(&A.apps.msgr, B.own, t3, M17L_VIA_VOICE) != 0);
    tx_opts_t lose = {6, -1, false};
    voice_tx(&A, &B, B.own, 60, &lose, &r);
    report("3 A->B 80-byte text, frame 6 lost", &r);
    CHECK(r.lost >= 1 && r.voice_match == r.frames_rx && r.voice_independent);
    CHECK(inbox_find(&B, t3) != NULL);
    CHECK(B.apps.lt.voice_lost >= 1);

    /* 4. a data half corrupted after the decoder (bit errors the FEC let through): the VD CRC rejects it */
    const char *t4 = "Corrupted once, delivered by its repeat";
    uint32_t crc0 = B.apps.msgr.rx.crc_fail;
    m17l_msgr_send_text(&A.apps.msgr, B.own, t4, M17L_VIA_VOICE);
    tx_opts_t corrupt = {-1, 2, false};
    voice_tx(&A, &B, B.own, 50, &corrupt, &r);
    report("4 A->B text, data half 2 corrupted", &r);
    CHECK(B.apps.msgr.rx.crc_fail > crc0);
    CHECK(inbox_find(&B, t4) != NULL && inbox_count(&B, t4) == 1);

    /* 5. the same transmission received twice (a retransmission or a second path): one inbox entry */
    const char *t5 = "Only once in the inbox";
    m17l_msgr_send_text(&A.apps.msgr, B.own, t5, M17L_VIA_VOICE);
    tx_opts_t dup = {-1, -1, true};
    uint32_t dup0 = B.apps.msgr.c.rx_dup;
    voice_tx(&A, &B, B.own, 30, &dup, &r);
    report("5 A->B text, received twice", &r);
    CHECK(inbox_count(&B, t5) == 1 && B.apps.msgr.c.rx_dup > dup0);

    /* 5b. B talks: the receipts for 3, 4 and 5 ride on it (B's queue holds M17L_VD_TXQ messages) */
    voice_tx(&B, &A, A.own, 60, &clean, &r);
    report("5b B->A voice, receipts for 3-5", &r);
    int delivered = 0;
    for (unsigned i = 0; i < A.apps.msgr.n_sent; i++)
        delivered += m17l_msgr_sent_at(&A.apps.msgr, i)->state == M17L_MSG_DELIVERED;
    CHECK(delivered >= 4);
    CHECK(m17l_vd_tx_queued(&B.apps.vtx) == 0);

    /* 6. packets: VD with a receipt request (RAW 0x00), and plain SMS (0x05, no receipt) */
    int crc_ok;
    const char *t6 = "Packet with a receipt";
    uint32_t m6 = m17l_msgr_send_text(&A.apps.msgr, B.own, t6, M17L_VIA_PACKET);
    m17l_apps_poll(&A.apps);
    CHECK(A.npk == 1 && A.pk_type[0] == 0x00);
    int got = packet_tx(&A, &B, &crc_ok);
    printf("  %-34s packets received %d, identical %d\n", "6a A->B packet (VD RAW)", got, crc_ok);
    CHECK(got == 1 && crc_ok == 1 && inbox_find(&B, t6) != NULL);
    CHECK(m17l_msgr_find(&A.apps.msgr, m6)->state == M17L_MSG_SENT);
    voice_tx(&B, &A, A.own, 25, &clean, &r);  /* the receipt rides on B's next voice transmission */
    report("6b B->A voice, packet receipt", &r);
    CHECK(m17l_msgr_find(&A.apps.msgr, m6)->state == M17L_MSG_DELIVERED);
    A.apps.msgr.set.ask_receipt = false;
    const char *t7 = "Plain M17 SMS";
    m17l_msgr_send_text(&A.apps.msgr, B.own, t7, M17L_VIA_PACKET);
    m17l_apps_poll(&A.apps);
    CHECK(A.npk == 1 && A.pk_type[0] == 0x05);
    got = packet_tx(&A, &B, &crc_ok);
    printf("  %-34s packets received %d, identical %d\n", "6c A->B packet (SMS 0x05)", got, crc_ok);
    const m17l_msg_t *s7 = inbox_find(&B, t7);
    CHECK(got == 1 && crc_ok == 1 && s7 != NULL && (s7->flags & M17L_MSG_F_SMS));
    A.apps.msgr.set.ask_receipt = true;

    /* 7. data queue saturated: voice goes out every 40 ms all the same, bit for bit as without data */
    A.apps.msgr.set.share_battery = true;
    int queued = 0, refused = 0;
    char tx[40];
    for (int i = 0; i < 8; i++) {
        snprintf(tx, sizeof tx, "Load %02d", i);
        const m17l_msg_t *e = m17l_msgr_find(&A.apps.msgr, m17l_msgr_send_text(&A.apps.msgr, B.own, tx,
                                                                               M17L_VIA_VOICE));
        queued += e != NULL && e->state == M17L_MSG_QUEUED;
        refused += e != NULL && e->state == M17L_MSG_FAILED;
    }
    CHECK(queued == (int)M17L_VD_TXQ && refused == 8 - (int)M17L_VD_TXQ);
    voice_tx(&A, &B, B.own, 120, &clean, &r);
    report("7 A->B data queue full", &r);
    CHECK(r.frames_rx == r.frames && r.voice_match == r.frames && r.voice_independent);
    unsigned loads = 0;
    for (unsigned i = 0; i < B.apps.msgr.n_inbox; i++)
        loads += strncmp(m17l_msgr_inbox_at(&B.apps.msgr, i)->text, "Load ", 5) == 0;
    CHECK(loads == M17L_VD_TXQ);
    printf("    queue full: %d queued, %d refused at once (FAILED, resend by hand), %u delivered; voice untouched\n",
           queued, refused, loads);
    /* the battery report goes with the next transmission that has room */
    voice_tx(&A, &B, B.own, 25, &clean, &r);
    report("7b A->B voice, battery report", &r);
    CHECK(B.apps.msgr.c.rx_reports >= 1);
    A.apps.msgr.set.share_battery = false;

    /* 8. counters a host or the Health screen shows */
    printf("  B: vd ok %lu, crc_fail %lu, dup %lu, lost slots %lu; A: restarts %lu\n",
           (unsigned long)B.apps.msgr.c.rx_vd, (unsigned long)B.apps.msgr.rx.crc_fail,
           (unsigned long)B.apps.msgr.c.rx_dup, (unsigned long)B.apps.lt.voice_lost,
           (unsigned long)A.apps.c.tx_restarts);

    if (js != NULL) {
        fprintf(js, "],\"checks\":%d,\"fails\":%d}\n", checks, fails);
        fclose(js);
    }
    printf("%d checks, %d failures. SIMULATION: synthetic IQ and an independent decoder, not RF or hardware.\n",
           checks, fails);
    return fails ? 1 : 0;
}
