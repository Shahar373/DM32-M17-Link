/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 *
 * m17link: offline generator and decoder for M17 test signals.
 *
 *   m17link gen    -> synthetic symbols / baseband (Hz) / complex IQ files
 *   m17link decode -> JSON-lines events, WAV voice, binary payloads, summary
 *   m17link info   -> version, spec, codec availability
 *
 * The generator writes files only. Nothing here touches a radio or an SDR
 * transmitter. Synthetic outputs are labelled as such in their SigMF metadata.
 */
#include "m17link/m17.h"
#include "m17link/rx.h"
#include "m17link/tx.h"
#include "m17link/iq.h"
#include "m17link/voice.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static void die(const char *m) { fprintf(stderr, "m17link: %s\n", m); exit(2); }

static const char *arg(int argc, char **argv, const char *name, const char *def)
{
    for (int i = 2; i < argc - 1; i++) if (!strcmp(argv[i], name)) return argv[i + 1];
    return def;
}
static int flag(int argc, char **argv, const char *name)
{
    for (int i = 2; i < argc; i++) if (!strcmp(argv[i], name)) return 1;
    return 0;
}

/* ---- WAV (16-bit PCM mono) ------------------------------------------- */
static void wav_header(FILE *f, uint32_t rate, uint32_t nsamp)
{
    uint32_t data = nsamp * 2, riff = 36 + data, br = rate * 2, fmt = 16;
    uint16_t pcm = 1, ch = 1, ba = 2, bits = 16;
    fwrite("RIFF", 1, 4, f); fwrite(&riff, 4, 1, f); fwrite("WAVEfmt ", 1, 8, f);
    fwrite(&fmt, 4, 1, f); fwrite(&pcm, 2, 1, f); fwrite(&ch, 2, 1, f); fwrite(&rate, 4, 1, f);
    fwrite(&br, 4, 1, f); fwrite(&ba, 2, 1, f); fwrite(&bits, 2, 1, f); fwrite("data", 1, 4, f);
    fwrite(&data, 4, 1, f);
}

static int16_t *wav_read(const char *path, uint32_t *rate, size_t *n)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    uint8_t h[12];
    if (fread(h, 1, 12, f) != 12 || memcmp(h, "RIFF", 4) || memcmp(h + 8, "WAVE", 4)) { fclose(f); return NULL; }
    uint16_t fmt_tag = 0, ch = 0, bits = 0; *rate = 0;
    for (;;) {
        uint8_t ck[8];
        if (fread(ck, 1, 8, f) != 8) break;
        uint32_t len = ck[4] | ck[5] << 8 | ck[6] << 16 | (uint32_t)ck[7] << 24;
        if (!memcmp(ck, "fmt ", 4)) {
            uint8_t b[40] = {0};
            if (len > sizeof b || fread(b, 1, len, f) != len) break;
            fmt_tag = b[0] | b[1] << 8; ch = b[2] | b[3] << 8;
            *rate = b[4] | b[5] << 8 | b[6] << 16 | (uint32_t)b[7] << 24; bits = b[14] | b[15] << 8;
        } else if (!memcmp(ck, "data", 4)) {
            if (fmt_tag != 1 || ch != 1 || bits != 16) break;
            int16_t *d = malloc(len ? len : 2);
            *n = fread(d, 2, len / 2, f);
            fclose(f);
            return d;
        } else fseek(f, (long)(len + (len & 1)), SEEK_CUR);
    }
    fclose(f);
    return NULL;
}

/* ---- gaussian noise ---------------------------------------------------- */
static uint64_t rs = 0x9E3779B97F4A7C15ULL;
static double urand(void) { rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return ((rs >> 11) + 0.5) / 9007199254740992.0; }
static double grand(void) { return sqrt(-2 * log(urand())) * cos(2 * M_PI * urand()); }

/* ---- SigMF ------------------------------------------------------------- */
static void write_sigmf(const char *data_path, const char *datatype, double rate, double freq,
                        const char *desc, int synthetic)
{
    char p[1024];
    snprintf(p, sizeof p, "%s", data_path);
    char *dot = strrchr(p, '.');
    if (dot) *dot = 0;
    strncat(p, ".sigmf-meta", sizeof p - strlen(p) - 1);
    FILE *f = fopen(p, "w");
    if (!f) return;
    fprintf(f, "{\n  \"global\": {\n    \"core:datatype\": \"%s\",\n    \"core:sample_rate\": %.1f,\n"
               "    \"core:version\": \"1.0.0\",\n    \"core:description\": \"%s\",\n"
               "    \"core:recorder\": \"m17link %s\",\n    \"m17link:synthetic\": %s,\n"
               "    \"m17link:spec_version\": \"%s\"\n  },\n"
               "  \"captures\": [ { \"core:sample_start\": 0, \"core:frequency\": %.1f } ],\n"
               "  \"annotations\": []\n}\n",
            datatype, rate, desc, M17LINK_VERSION_STRING, synthetic ? "true" : "false", M17LINK_SPEC_VERSION, freq);
    fclose(f);
}

/* ---- gen --------------------------------------------------------------- */
static int cmd_gen(int argc, char **argv)
{
    const char *mode = arg(argc, argv, "--mode", "stream");
    const char *out = arg(argc, argv, "--out", NULL);
    const char *fmt = arg(argc, argv, "--format", "f32");
    const char *src = arg(argc, argv, "--src", "N0CALL");
    const char *dst = arg(argc, argv, "--dst", "@ALL");
    int can = atoi(arg(argc, argv, "--can", "0"));
    int frames = atoi(arg(argc, argv, "--frames", "25"));
    double rate = atof(arg(argc, argv, "--rate", "48000"));
    double offset = atof(arg(argc, argv, "--offset", "0"));
    double cnr = atof(arg(argc, argv, "--cnr", "200"));
    double ppm = atof(arg(argc, argv, "--clock-ppm", "0"));
    double devscale = atof(arg(argc, argv, "--dev-scale", "1.0"));
    int repeat = atoi(arg(argc, argv, "--repeat", "1"));
    const char *text = arg(argc, argv, "--text", NULL);
    const char *voice_wav = arg(argc, argv, "--voice-wav", NULL);
    int vrate = atoi(arg(argc, argv, "--codec", "3200"));
    unsigned seed = (unsigned)atoi(arg(argc, argv, "--seed", "1"));
    if (!out) die("gen: --out FILE required");
    rs ^= (uint64_t)seed * 0x2545F4914F6CDD1DULL;

    m17_lsf_t l = {0};
    if (m17_addr_encode(src, &l.src) || m17_addr_encode(dst, &l.dst)) die("gen: invalid callsign");
    m17_type_t t = {0};
    t.can = (uint8_t)can;
    size_t cap = 200000;
    int8_t *sym = malloc(cap * (size_t)repeat + 4096);
    size_t ns = 0;
    uint8_t lsf[30];
    for (int r = 0; r < repeat; r++) {
        size_t k = 0;
        if (!strcmp(mode, "stream") || !strcmp(mode, "voice") || !strcmp(mode, "voice-data")) {
            t.stream = true;
            t.data_type = !strcmp(mode, "stream") ? M17_TYPE_DT_DATA :
                          (!strcmp(mode, "voice") && vrate == 3200) ? M17_TYPE_DT_VOICE : M17_TYPE_DT_VOICE_DATA;
            l.type = m17_type_pack(&t);
            m17_lsf_to_bytes(&l, lsf);
            uint8_t *pl = calloc((size_t)frames + 1, 16);
            if (!strcmp(mode, "stream")) {
                for (int f = 0; f < frames; f++) for (int b = 0; b < 16; b++) pl[16 * f + b] = (uint8_t)(16 * f + b);
            } else {
                if (!voice_wav) die("gen: --voice-wav FILE (8 kHz mono 16-bit) required for voice modes");
                uint32_t wr; size_t wn; int16_t *pcm = wav_read(voice_wav, &wr, &wn);
                if (!pcm || wr != 8000) die("gen: voice WAV must be 8000 Hz mono 16-bit PCM");
                m17_voice_t *v = m17_voice_new(!strcmp(mode, "voice") ? vrate : 1600);
                if (!v) die(m17_voice_error());
                frames = (int)((wn + 319) / 320);
                pl = realloc(pl, (size_t)frames * 16);
                for (int f = 0; f < frames; f++) {
                    int16_t blk[320] = {0};
                    size_t c = wn - (size_t)f * 320 > 320 ? 320 : wn - (size_t)f * 320;
                    memcpy(blk, pcm + (size_t)f * 320, c * 2);
                    uint8_t d8[8];
                    for (int b = 0; b < 8; b++) d8[b] = (uint8_t)(8 * f + b); /* known data for voice+data */
                    m17_voice_encode(v, blk, d8, pl + 16 * f);
                }
                m17_voice_free(v); free(pcm);
            }
            k = m17_tx_stream_symbols(lsf, pl, (size_t)frames, sym + ns, cap);
            free(pl);
        } else if (!strcmp(mode, "packet")) {
            t.stream = false;
            l.type = m17_type_pack(&t);
            m17_lsf_to_bytes(&l, lsf);
            uint8_t data[M17_PACKET_MAX_DATA]; size_t len;
            if (text) {
                len = strlen(text) + 2;
                if (len > sizeof data) die("gen: text too long (max 821 bytes)");
                data[0] = 0x05; memcpy(data + 1, text, len - 1);
            } else {
                len = 100; data[0] = 0x00;
                for (size_t b = 1; b < len; b++) data[b] = (uint8_t)b;
            }
            k = m17_tx_packet_symbols(lsf, data, len, sym + ns, cap);
        } else if (!strcmp(mode, "bert")) {
            k = m17_tx_bert_symbols((size_t)frames, sym + ns, cap);
        } else die("gen: --mode stream|voice|voice-data|packet|bert");
        if (!k) die("gen: encoding failed");
        ns += k;
    }

    FILE *f = fopen(out, "wb");
    if (!f) die("gen: cannot open output");
    if (!strcmp(fmt, "sym")) {
        fwrite(sym, 1, ns, f);
        fclose(f);
        fprintf(stderr, "wrote %zu symbols (int8)\n", ns);
        free(sym);
        return 0;
    }
    int sps = 10;
    double brate = 48000.0;
    size_t nb = (ns + 8) * (size_t)sps;
    float *bb = malloc(nb * sizeof(float) + 64);
    m17_modulate_baseband(sym, ns, sps, bb, nb);
    for (size_t i = 0; i < nb; i++) bb[i] = (float)(bb[i] * devscale);
    /* clock error: resample the baseband (cubic) by 1+ppm */
    if (ppm != 0) {
        double r = 1.0 + ppm * 1e-6;
        size_t n2 = (size_t)((double)nb / r) - 4;
        float *b2 = malloc(n2 * sizeof(float));
        for (size_t i = 0; i < n2; i++) {
            double p = (double)i * r; size_t j = (size_t)p; double m = p - (double)j;
            float a = bb[j ? j - 1 : 0], b = bb[j], c = bb[j + 1], d = bb[j + 2];
            b2[i] = (float)(b + 0.5 * m * (c - a + m * (2 * a - 5 * b + 4 * c - d + m * (3 * (b - c) + d - a))));
        }
        free(bb); bb = b2; nb = n2;
    }
    if (!strcmp(fmt, "f32")) {
        fwrite(bb, sizeof(float), nb, f);
        fclose(f);
        write_sigmf(out, "rf32_le", brate, 0, "M17 FM discriminator baseband in Hz (synthetic)", 1);
        fprintf(stderr, "wrote %zu baseband samples @ %.0f Hz (deviation in Hz)\n", nb, brate);
    } else if (!strcmp(fmt, "cf32")) {
        int up = (int)lround(rate / brate);
        if (up < 1 || fabs(up * brate - rate) > 1e-6) die("gen: --rate for cf32 must be a multiple of 48000");
        size_t ni = nb * (size_t)up;
        float *iq = malloc(ni * 2 * sizeof(float)), *dev = malloc(ni * sizeof(float));
        for (size_t i = 0; i < ni; i++) dev[i] = bb[i / (size_t)up]; /* zero-order hold; signal is band-limited by RRC */
        double ph = urand() * 2 * M_PI;
        m17_fm_iq(dev, ni, rate, offset, &ph, iq);
        /* AWGN: CNR in dB referred to a 9 kHz noise bandwidth */
        double n0 = 1.0 / (pow(10, cnr / 10) * 9000.0), sigma = sqrt(n0 * rate / 2.0);
        if (cnr < 199) for (size_t i = 0; i < 2 * ni; i++) iq[i] += (float)(sigma * grand());
        fwrite(iq, sizeof(float), 2 * ni, f);
        fclose(f);
        char desc[256];
        snprintf(desc, sizeof desc, "M17 %s, synthetic FM IQ, offset %.1f Hz, CNR %.1f dB/9kHz, clock %.0f ppm",
                 mode, offset, cnr, ppm);
        write_sigmf(out, "cf32_le", rate, 0, desc, 1);
        fprintf(stderr, "wrote %zu IQ samples @ %.0f Hz\n", ni, rate);
        free(iq); free(dev);
    } else die("gen: --format sym|f32|cf32");
    free(bb); free(sym);
    return 0;
}

/* ---- decode ------------------------------------------------------------ */
typedef struct {
    FILE *json, *wav, *bin, *c2out;
    m17_voice_t *v3200, *v1600;
    uint32_t wav_samples;
    int voice_mode; /* 0 none, 3200, 1600 */
    int last_fn;                /* -1: no stream frame in this call yet */
    uint64_t last_frame_sample; /* a call survives a resync within CALL_GAP_SAMPLES */
    bool lsf_ok;
    uint64_t trusted_frames, voice_frames, packets;
} dec_ctx_t;

#define CALL_GAP_SAMPLES (2 * 48000)   /* 2 s at the receiver's 48 kS/s: a resync after longer starts a new call */
#define MAX_FILL_FRAMES 25             /* at most 1 s of missing frames is filled */

static void call_reset(dec_ctx_t *c)
{
    c->voice_mode = 0; c->lsf_ok = false; c->last_fn = -1;
    m17_voice_reset(c->v3200); m17_voice_reset(c->v1600);
}

/* One stream frame (40 ms) of audio to the WAV: decoded, or concealed (m17_voice_conceal) when payload is NULL, lost
 * or untrusted. Silence at once was measured to mute far more of a weak signal (docs/development/VOICE_QUALITY.md) */
static void voice_out(dec_ctx_t *c, const uint8_t *payload)
{
    m17_voice_t *v = c->voice_mode == 3200 ? c->v3200 : c->v1600;
    int16_t pcm[M17_VOICE_SAMPLES] = {0};
    if (v) { if (payload) m17_voice_decode(v, payload, pcm); else m17_voice_conceal(v, pcm); }
    fwrite(pcm, 2, M17_VOICE_SAMPLES, c->wav);
    c->wav_samples += M17_VOICE_SAMPLES; c->voice_frames++;
}

static void hexs(FILE *f, const uint8_t *b, size_t n) { for (size_t i = 0; i < n; i++) fprintf(f, "%02x", b[i]); }

static void on_event(const m17_event_t *e, void *u)
{
    dec_ctx_t *c = u;
    static const char *names[] = { "", "sync", "lsf", "stream", "packet_frame", "packet", "bert", "eot", "lost" };
    static const char *ft[] = { "none", "lsf", "stream", "packet", "bert", "eot" };
    FILE *j = c->json;
    if (j) fprintf(j, "{\"event\":\"%s\",\"frame\":\"%s\",\"sample\":%llu,\"sync_err\":%.4f,\"offset\":%.1f",
                   names[e->type], ft[e->frame_type], (unsigned long long)e->sample_index, e->sync_error, e->offset);
    switch (e->type) {
    case M17_EV_SYNC:
        /* A resync inside a call (a fade, a burst of noise) keeps the call's LSF: dropping it lost every frame until
         * the LSF was rebuilt from LICH, 240 ms or more each time. Only a long gap starts afresh */
        if (c->last_fn < 0 || e->sample_index - c->last_frame_sample > CALL_GAP_SAMPLES) call_reset(c);
        break;
    case M17_EV_EOT: call_reset(c); break;
    case M17_EV_LSF: {
        m17_lsf_t l; m17_lsf_from_bytes(e->lsf, &l);
        char s[16], d[16]; m17_addr_decode(l.src, s, sizeof s); m17_addr_decode(l.dst, d, sizeof d);
        m17_type_t t; m17_type_unpack(l.type, &t);
        if (e->lsf_crc_ok) {
            c->lsf_ok = true;
            c->voice_mode = (t.stream && t.enc_type == 0) ? (t.data_type == 2 ? 3200 : t.data_type == 3 ? 1600 : 0) : 0;
        }
        if (j) {
            fprintf(j, ",\"crc_ok\":%s,\"from_lich\":%s,\"src\":\"%s\",\"dst\":\"%s\",\"type\":%u,\"mode\":\"%s\","
                       "\"data_type\":%u,\"enc\":%u,\"can\":%u,\"lsf\":\"",
                    e->lsf_crc_ok ? "true" : "false", e->lsf_from_lich ? "true" : "false", s, d, l.type,
                    t.stream ? "stream" : "packet", t.data_type, t.enc_type, t.can);
            hexs(j, e->lsf, 30); fputc('"', j);
            if (e->lsf_crc_ok && t.enc_type == 0 && t.enc_subtype == M17_TYPE_META_GNSS) {
                m17_gnss_t g; m17_meta_gnss_decode(l.meta, &g);
                fprintf(j, ",\"gnss\":{\"valid\":%u,\"lat\":%.6f,\"lon\":%.6f}", g.validity, g.lat_deg, g.lon_deg);
            }
        }
        break;
    }
    case M17_EV_STREAM: {
        const m17_stream_frame_t *s = &e->stream;
        if (j) {
            fprintf(j, ",\"fn\":%u,\"eos\":%s,\"lich_ok\":%s,\"lich_cnt\":%u,\"trusted\":%s,\"fec_corrected\":%d,\"payload\":\"",
                    s->fn & 0x7FFF, (s->fn & 0x8000) ? "true" : "false", s->lich_ok ? "true" : "false",
                    s->lich_cnt, e->trusted ? "true" : "false", e->fec.corrected_bits);
            hexs(j, s->payload, 16); fputc('"', j);
        }
        if (e->trusted) c->trusted_frames++;
        if (e->trusted && c->bin && c->voice_mode == 0 && c->lsf_ok) fwrite(s->payload, 1, 16, c->bin);
        if (e->trusted && c->bin && c->voice_mode == 1600) fwrite(s->payload + 8, 1, 8, c->bin);
        if (c->c2out && c->voice_mode && e->trusted)
            fwrite(s->payload, 1, c->voice_mode == 3200 ? 16 : 8, c->c2out);
        if (c->wav && c->voice_mode) {
            /* An untrusted frame's number is not meaningful: it takes the next number */
            int fn = e->trusted || c->last_fn < 0 ? s->fn & 0x7FFF : (c->last_fn + 1) & 0x7FFF;
            if (c->last_fn >= 0) {   /* frames the receiver never delivered keep their 40 ms */
                int missing = (fn - c->last_fn - 1) & 0x7FFF;
                if (missing <= MAX_FILL_FRAMES)
                    for (int k = 0; k < missing; k++) voice_out(c, NULL);
            }
            voice_out(c, e->trusted ? s->payload : NULL);
            c->last_fn = fn; c->last_frame_sample = e->sample_index;
        }
        break;
    }
    case M17_EV_PACKET_FRAME:
        if (j) fprintf(j, ",\"eof\":%s,\"counter\":%u,\"fec_corrected\":%d", e->packet_frame.eof ? "true" : "false",
                       e->packet_frame.counter, e->fec.corrected_bits);
        break;
    case M17_EV_PACKET:
        c->packets++;
        if (j) {
            fprintf(j, ",\"crc_ok\":%s,\"len\":%zu,\"data\":\"", e->packet_crc_ok ? "true" : "false", e->packet_len);
            hexs(j, e->packet_data, e->packet_len); fputc('"', j);
            if (e->packet_crc_ok && e->packet_len > 1 && e->packet_data[0] == 0x05) {
                fputs(",\"sms\":\"", j);
                for (size_t i = 1; i < e->packet_len && e->packet_data[i]; i++) {
                    uint8_t ch = e->packet_data[i];
                    if (ch == '"' || ch == '\\') fprintf(j, "\\%c", ch);
                    else if (ch < 0x20) fprintf(j, "\\u%04x", ch);
                    else fputc(ch, j);
                }
                fputc('"', j);
            }
        }
        if (c->bin && e->packet_crc_ok) fwrite(e->packet_data, 1, e->packet_len, c->bin);
        break;
    case M17_EV_BERT:
        if (j) fprintf(j, ",\"synced\":%s,\"bits\":%llu,\"errors\":%llu,\"fec_corrected\":%d",
                       e->bert_synced ? "true" : "false", (unsigned long long)e->bert_bits,
                       (unsigned long long)e->bert_errors, e->fec.corrected_bits);
        break;
    default: break;
    }
    if (j) fputs("}\n", j);
}

static int cmd_decode(int argc, char **argv)
{
    const char *in = arg(argc, argv, "--in", NULL);
    const char *fmt = arg(argc, argv, "--format", NULL);
    double rate = atof(arg(argc, argv, "--rate", "0"));
    double tune = atof(arg(argc, argv, "--tune", "0"));
    const char *json = arg(argc, argv, "--json", "-");
    const char *wav = arg(argc, argv, "--wav", NULL);
    const char *bin = arg(argc, argv, "--payload-out", NULL);
    bool invert = flag(argc, argv, "--invert");
    if (!in) die("decode: --in FILE required");
    if (!fmt) {
        const char *d = strrchr(in, '.');
        fmt = !d ? "f32" : !strcmp(d, ".cf32") ? "cf32" : !strcmp(d, ".sym") ? "sym" : !strcmp(d, ".wav") ? "wav" : "f32";
    }
    dec_ctx_t c = {0};
    c.last_fn = -1;
    c.json = !strcmp(json, "-") ? stdout : !strcmp(json, "none") ? NULL : fopen(json, "w");
    if (wav) {
        c.wav = fopen(wav, "wb");
        if (!c.wav) die("decode: cannot open --wav output");
        wav_header(c.wav, 8000, 0);
        c.v3200 = m17_voice_new(3200); c.v1600 = m17_voice_new(1600);
        if (!c.v3200) fprintf(stderr, "m17link: voice output disabled: %s\n", m17_voice_error());
    }
    if (bin) c.bin = fopen(bin, "wb");
    const char *c2o = arg(argc, argv, "--codec-out", NULL);
    if (c2o) c.c2out = fopen(c2o, "wb");
    FILE *f = fopen(in, "rb");
    if (!f) die("decode: cannot open input");
    clock_t t0 = clock();
    m17_rx_config_t rc;
    const m17_rx_counters_t *cn;
    m17_rx_t *rx = NULL; m17_iq_rx_t *iq = NULL;
    size_t total = 0;
    if (!strcmp(fmt, "cf32")) {
        if (rate <= 0) die("decode: --rate required for cf32");
        m17_iq_config_t qc = { .sample_rate = rate, .tune_offset_hz = tune };
        m17_rx_default_config(&rc, 48000); rc.invert = invert;
        iq = m17_iq_rx_new(&qc, &rc, on_event, &c);
        if (!iq) die("decode: bad IQ configuration (rate must be >= 48000)");
        float buf[8192];
        size_t n;
        while ((n = fread(buf, sizeof(float) * 2, 4096, f)) > 0) { m17_iq_rx_feed(iq, buf, n); total += n; }
        m17_iq_rx_flush(iq);
        cn = m17_rx_counters(m17_iq_rx_inner(iq));
    } else {
        float *x = NULL; size_t n = 0;
        if (!strcmp(fmt, "sym")) {
            int8_t b[4096]; size_t k;
            x = malloc(1);
            while ((k = fread(b, 1, sizeof b, f)) > 0) {
                x = realloc(x, (n + k) * sizeof(float));
                for (size_t i = 0; i < k; i++) x[n + i] = b[i];
                n += k;
            }
            m17_rx_default_config(&rc, 4800); rc.sps = 1; rc.matched_filter = false;
        } else if (!strcmp(fmt, "wav")) {
            fclose(f); f = NULL;
            uint32_t wr; int16_t *pcm = wav_read(in, &wr, &n);
            if (!pcm) die("decode: WAV must be 16-bit PCM mono");
            x = malloc(n * sizeof(float));
            /* discriminator audio: unknown scale; the sync fit estimates gain and offset */
            for (size_t i = 0; i < n; i++) x[i] = pcm[i];
            free(pcm);
            m17_rx_default_config(&rc, wr);
            if (rc.sps * 4800 != (int)wr) die("decode: WAV rate must be a multiple of 4800 (24000, 48000, 96000)");
        } else {
            if (rate <= 0) rate = 48000;
            float b[4096]; size_t k;
            x = malloc(1);
            while ((k = fread(b, sizeof(float), 4096, f)) > 0) {
                x = realloc(x, (n + k) * sizeof(float)); memcpy(x + n, b, k * sizeof(float)); n += k;
            }
            m17_rx_default_config(&rc, rate);
            if (fabs(rc.sps * 4800.0 - rate) > 1e-6) die("decode: baseband rate must be a multiple of 4800");
        }
        rc.invert = invert;
        rx = m17_rx_new(&rc, on_event, &c);
        if (!rx) die("decode: bad receiver configuration");
        m17_rx_feed(rx, x, n);
        m17_rx_flush(rx);
        total = n;
        cn = m17_rx_counters(rx);
        free(x);
    }
    if (f) fclose(f);
    double secs = (double)(clock() - t0) / CLOCKS_PER_SEC;
    fprintf(stderr,
            "summary: samples=%zu syncs=%llu lost=%llu frames lsf=%llu stream=%llu packet=%llu bert=%llu eot=%llu\n"
            "         lsf_crc_fail=%llu lich_fail=%llu untrusted=%llu packets ok=%llu crc_fail=%llu\n"
            "         fec_estimated_raw_ber=%.5f (type-3 bits changed by the Viterbi decoder; an estimate, not a measurement)\n"
            "         cpu=%.3fs\n",
            total, (unsigned long long)cn->syncs_acquired, (unsigned long long)cn->sync_lost,
            (unsigned long long)cn->frames[1], (unsigned long long)cn->frames[2], (unsigned long long)cn->frames[3],
            (unsigned long long)cn->frames[4], (unsigned long long)cn->frames[5], (unsigned long long)cn->lsf_crc_fail,
            (unsigned long long)cn->lich_fail, (unsigned long long)cn->frames_untrusted,
            (unsigned long long)cn->packets_ok, (unsigned long long)cn->packets_crc_fail,
            cn->fec_total_bits ? (double)cn->fec_corrected_bits / (double)cn->fec_total_bits : 0.0, secs);
    if (c.wav) {
        fseek(c.wav, 0, SEEK_SET); wav_header(c.wav, 8000, c.wav_samples); fclose(c.wav);
        fprintf(stderr, "         voice frames=%llu -> %s\n", (unsigned long long)c.voice_frames, wav);
    }
    if (c.bin) fclose(c.bin);
    if (c.c2out) fclose(c.c2out);
    if (c.json && c.json != stdout) fclose(c.json);
    m17_voice_free(c.v3200); m17_voice_free(c.v1600);
    if (rx) m17_rx_free(rx);
    if (iq) m17_iq_rx_free(iq);
    return 0;
}

static int cmd_info(void)
{
    int ok = m17_voice_load(NULL) == 0;
    printf("{\"m17link\":\"%s\",\"spec\":\"%s\",\"codec2\":%s}\n", M17LINK_VERSION_STRING, M17LINK_SPEC_VERSION,
           ok ? "true" : "false");
    return 0;
}

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr,
                "usage: m17link gen --mode stream|voice|voice-data|packet|bert --out FILE [--format sym|f32|cf32]\n"
                "                   [--src CALL] [--dst CALL] [--can N] [--frames N] [--text MSG] [--voice-wav F]\n"
                "                   [--codec 3200|1600] [--rate HZ] [--offset HZ] [--cnr DB] [--clock-ppm P]\n"
                "                   [--dev-scale X] [--repeat N] [--seed N]\n"
                "       m17link decode --in FILE [--format sym|f32|cf32|wav] [--rate HZ] [--tune HZ]\n"
                "                   [--json FILE|-|none] [--wav OUT.wav] [--payload-out FILE] [--codec-out FILE]\n"
                "                   [--invert]\n"
                "       m17link info\n");
        return 2;
    }
    if (!strcmp(argv[1], "gen")) return cmd_gen(argc, argv);
    if (!strcmp(argv[1], "decode")) return cmd_decode(argc, argv);
    if (!strcmp(argv[1], "info")) return cmd_info();
    die("unknown command");
    return 2;
}
