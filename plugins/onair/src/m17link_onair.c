/* SPDX-License-Identifier: MIT
 * OnAir SDR plugin adapter for M17Link Core. Uses only the plugin ABI header (sdk/onair_plugin.h, CC0-1.0);
 * no OnAir code is included or linked. Receive only: this plugin never transmits.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "onair_plugin.h"
#include "m17link/iq.h"
#include "m17link/m17.h"
#include "m17link/rx.h"
#include "m17link/voice.h"
#include "m17l_vd.h"

#define PLUGIN_ID "m17link-m17"

typedef struct {
    const OnAirHostApi *h;
    m17_iq_rx_t *rx;
    double rate, centre, offset;
    int invert, audio;
    m17_voice_t *voice;
    int voice_rate;          /* 3200 / 1600 of the current stream, 0 = not voice */
    int voice_open_rate;     /* the rate s->voice was made for */
    int last_fn;             /* -1: no voice frame of this call yet */
    char src[12], dst[12];
    uint64_t src_v;          /* the LSF source as a 48-bit address (VD duplicate filter) */
    int lsf_enc;             /* the current LSF says encrypted: nothing of it is shown as text */
    int vd_stream;           /* Codec 2 1600 voice+data stream: VD slots in payload[8..15] */
    m17l_vd_rx_t vd;
    unsigned long long vd_msgs;
    unsigned long long lsf_ok, lsf_bad, stream_frames, packets_ok, packets_bad, bert_bits, bert_errors;
    double last_status;
} inst_t;

static void slog(inst_t *s, int lvl, const char *m) { if (s->h->log) s->h->log(s->h->ctx, lvl, m); }

static void cell_text(OnAirCell *c, const char *t) { memset(c, 0, sizeof *c); c->type = ONAIR_COL_TEXT; c->s = t; }

static void row(inst_t *s, const char *type, const char *detail)
{
    OnAirCell c[5];
    memset(c, 0, sizeof c);
    c[0].type = ONAIR_COL_TIME; c[0].d = (double)time(NULL);
    cell_text(&c[1], type); cell_text(&c[2], s->src); cell_text(&c[3], s->dst); cell_text(&c[4], detail);
    if (s->h->table_row) s->h->table_row(s->h->ctx, "frames", 5, c);
}

static void addr(const uint8_t *b, char out[12])
{
    uint64_t v = 0;
    for (int i = 0; i < 6; i++) v = (v << 8) | b[i];
    out[0] = 0;
    (void)m17_addr_decode(v, out, 12);
    if (!out[0]) snprintf(out, 12, "?");
}

/* Wall-clock milliseconds for the VD duplicate filter (10 min window: whole seconds are enough, and portable) */
static uint32_t now_ms(void) { return (uint32_t)((uint64_t)time(NULL) * 1000u); }

/* A VD message the duplicate filter let through: text is shown (strict UTF-8), other types by name */
static void vd_show(inst_t *s, const m17l_vd_msg_t *m, const char *route)
{
    char d[320];
    s->vd_msgs++;
    if (m->type == M17L_VD_TEXT && m17l_utf8_ok(m->body, m->len)) {
        snprintf(d, sizeof d, "VD text (%s%s): %.*s", route, m->flags & M17L_VD_F_ACKREQ ? ", receipt asked" : "",
                 (int)m->len, (const char *)m->body);
        if (s->h->result_log) {
            char l[300];
            snprintf(l, sizeof l, "%s -> %s: %.*s", s->src, s->dst, (int)m->len, (const char *)m->body);
            s->h->result_log(s->h->ctx, l);
        }
    } else {
        snprintf(d, sizeof d, "VD type %u id %u (%s), not text", m->type, m->id, route);
    }
    row(s, "VD", d);
    OnAirField f[3] = {{"src", 1, 0, s->src}, {"dst", 1, 0, s->dst}, {"type", 0, (double)m->type, NULL}};
    if (s->h->emit_event) s->h->emit_event(s->h->ctx, "m17.vd", 3, f);
}

static void on_event(const m17_event_t *e, void *user)
{
    inst_t *s = user;
    char d[320];
    switch (e->type) {
    case M17_EV_LSF: {
        if (!e->lsf_crc_ok) { s->lsf_bad++; break; }
        s->lsf_ok++;
        addr(e->lsf, s->dst);
        addr(e->lsf + 6, s->src);
        s->src_v = 0;
        for (int i = 6; i < 12; i++) s->src_v = (s->src_v << 8) | e->lsf[i];
        uint16_t t = (uint16_t)((e->lsf[12] << 8) | e->lsf[13]);
        int stream = t & 1, dt = (t >> 1) & 3, enc = (t >> 3) & 3, can = (t >> 7) & 15;
        s->voice_rate = (stream && enc == 0) ? (dt == 2 ? 3200 : dt == 3 ? 1600 : 0) : 0;
        s->lsf_enc = enc != 0;
        s->vd_stream = stream && dt == 3 && enc == 0;
        snprintf(d, sizeof d, "%s %s CAN %d%s%s", stream ? "stream" : "packet",
                 dt == 2 ? "voice" : dt == 3 ? "voice+data" : "data", can, enc ? " ENCRYPTED (not decoded)" : "",
                 e->lsf_from_lich ? " (late entry)" : "");
        row(s, "LSF", d);
        if (s->h->status) {
            char st[64]; snprintf(st, sizeof st, "%s -> %s", s->src, s->dst);
            s->h->status(s->h->ctx, "station", st, ONAIR_LAMP_OK);
        }
        OnAirField f[3] = {{"src", 1, 0, s->src}, {"dst", 1, 0, s->dst}, {"can", 0, (double)can, NULL}};
        if (s->h->emit_event) s->h->emit_event(s->h->ctx, "m17.lsf", 3, f);
        break;
    }
    case M17_EV_STREAM:
        if (e->trusted) s->stream_frames++;
        if (s->vd_stream) {
            m17l_vd_msg_t m;
            if (m17l_vd_rx_slot(&s->vd, s->src_v, e->stream.payload + 8, !e->trusted, now_ms(), &m) == M17L_VD_RX_NEW)
                vd_show(s, &m, "1600 stream");
            if (e->stream.fn & 0x8000) m17l_vd_rx_end(&s->vd);
        }
        if (s->audio && s->voice_rate && s->h->audio_out && m17_voice_available()) {
            if (s->voice && s->voice_open_rate != s->voice_rate) { m17_voice_free(s->voice); s->voice = NULL; }
            if (!s->voice) { s->voice = m17_voice_new(s->voice_rate); s->voice_open_rate = s->voice_rate; s->last_fn = -1; }
            int16_t pcm[M17_VOICE_SAMPLES];
            float f[M17_VOICE_SAMPLES];
            /* An untrusted frame's number is not meaningful: it takes the next number */
            int fn = e->trusted || s->last_fn < 0 ? e->stream.fn & 0x7FFF : (s->last_fn + 1) & 0x7FFF;
            /* Frames never delivered, and frames not trusted, keep their 40 ms: concealed as the radio does
             * (m17_voice_conceal). Dropping them compressed the audio and starved OnAir's audio output. A gap
             * longer than 1 s is not filled */
            int missing = s->last_fn < 0 ? 0 : ((fn - s->last_fn - 1) & 0x7FFF);
            if (missing > 25) missing = 0;
            for (int k = 0; s->voice && k <= missing; k++) {
                int ok = k == missing && e->trusted ? m17_voice_decode(s->voice, e->stream.payload, pcm)
                                                    : m17_voice_conceal(s->voice, pcm);
                if (ok != M17_VOICE_SAMPLES) break;
                for (int i = 0; i < M17_VOICE_SAMPLES; i++) f[i] = pcm[i] / 32768.0f;
                s->h->audio_out(s->h->ctx, f, M17_VOICE_SAMPLES, 8000.0);
            }
            s->last_fn = fn;
        }
        if (e->stream.fn & 0x8000) {
            snprintf(d, sizeof d, "end of stream, %llu frames", s->stream_frames);
            row(s, "EOS", d);
            if (s->voice) { m17_voice_free(s->voice); s->voice = NULL; }
            s->last_fn = -1;
        }
        break;
    case M17_EV_PACKET: {
        if (!e->packet_crc_ok) { s->packets_bad++; row(s, "PACKET", "CRC FAIL"); break; }
        s->packets_ok++;
        const uint8_t *p = e->packet_data;
        size_t n = e->packet_len;
        if (s->lsf_enc) {
            snprintf(d, sizeof d, "encrypted, %zu bytes (not decoded)", n);
        } else if (n >= 2 && p[0] == 0x05) {
            /* SMS: exactly one NUL, at the end, and strict UTF-8 before it */
            if (p[n - 1] == 0 && memchr(p + 1, 0, n - 2) == NULL && m17l_utf8_ok(p + 1, n - 2)) {
                snprintf(d, sizeof d, "SMS: %.*s", (int)(n - 2 < 250 ? n - 2 : 250), (const char *)(p + 1));
                if (s->h->result_log) {
                    char l[300];
                    snprintf(l, sizeof l, "%s -> %s: %.*s", s->src, s->dst, (int)(n - 2 < 250 ? n - 2 : 250),
                             (const char *)(p + 1));
                    s->h->result_log(s->h->ctx, l);
                }
            } else {
                snprintf(d, sizeof d, "SMS, malformed (no single NUL terminator or not UTF-8), %zu bytes", n);
            }
        } else if (n >= 2 && p[0] == 0x00 && p[1] == M17L_VD_MAGIC) {
            /* M17Link VD message in a RAW packet: one whole message, nothing after it */
            m17l_vd_msg_t m;
            int len = m17l_vd_decode(p + 1, n - 1, &m);
            if (len == (int)(n - 1)) {
                if (m17l_vd_rx_message(&s->vd, s->src_v, p + 1, n - 1, now_ms(), &m) == M17L_VD_RX_NEW)
                    vd_show(s, &m, "packet");
                snprintf(d, sizeof d, "M17Link VD type %u id %u, CRC OK", m.type, m.id);
            } else {
                snprintf(d, sizeof d, "M17Link VD, invalid (%d), %zu bytes", len, n);
            }
        } else {
            snprintf(d, sizeof d, "type 0x%02x, %zu bytes, CRC OK", n ? p[0] : 0, n);
        }
        row(s, "PACKET", d);
        OnAirField f[3] = {{"src", 1, 0, s->src}, {"dst", 1, 0, s->dst}, {"bytes", 0, (double)n, NULL}};
        if (s->h->emit_event) s->h->emit_event(s->h->ctx, "m17.packet", 3, f);
        break;
    }
    case M17_EV_BERT:
        s->bert_bits = e->bert_bits; s->bert_errors = e->bert_errors;
        break;
    case M17_EV_EOT:
        if (s->voice) { m17_voice_free(s->voice); s->voice = NULL; }
        s->last_fn = -1;
        m17l_vd_rx_end(&s->vd);
        break;
    case M17_EV_LOST:
        m17l_vd_rx_end(&s->vd);
        if (s->h->status) s->h->status(s->h->ctx, "sync", "signal lost", ONAIR_LAMP_WARN);
        break;
    case M17_EV_SYNC:
        if (s->h->status) s->h->status(s->h->ctx, "sync", "locked", ONAIR_LAMP_OK);
        break;
    default:
        break;
    }
}

static void rebuild(inst_t *s)
{
    if (s->rx) { m17_iq_rx_free(s->rx); s->rx = NULL; }
    if (s->rate < 48000) { slog(s, ONAIR_LOG_WARN, "sample rate below 48 kS/s: waiting for a usable stream"); return; }
    m17_iq_config_t qc = { .sample_rate = s->rate, .tune_offset_hz = s->offset, .channel_bw_hz = 0 };
    m17_rx_config_t rc;
    m17_rx_default_config(&rc, 48000);
    rc.invert = s->invert != 0;
    s->rx = m17_iq_rx_new(&qc, &rc, on_event, s);
    if (!s->rx) slog(s, ONAIR_LOG_ERROR, "could not create the M17 receiver for this sample rate");
}

static void read_settings(inst_t *s)
{
    const OnAirHostApi *h = s->h;
    s->offset = h->get_setting_number ? h->get_setting_number(h->ctx, "tune_offset_hz", 0) : 0;
    s->invert = h->get_setting_flag ? h->get_setting_flag(h->ctx, "invert", 0) : 0;
    s->audio = h->get_setting_flag ? h->get_setting_flag(h->ctx, "audio", 1) : 1;
}

static void *p_create(const OnAirHostApi *host, const char *mode_id)
{
    if (!host || host->abi_version != ONAIR_PLUGIN_ABI_VERSION) return NULL;
    inst_t *s = calloc(1, sizeof *s);
    if (!s) return NULL;
    m17l_vd_rx_init(&s->vd);
    s->h = host;
    strcpy(s->src, "-"); strcpy(s->dst, "-");
    read_settings(s);
    if (m17_voice_load(NULL) != 0) slog(s, ONAIR_LOG_INFO, "libcodec2 not found: voice is not played, frames are still decoded");
    static const OnAirColumn cols[5] = {{"Time", ONAIR_COL_TIME}, {"Frame", ONAIR_COL_TEXT}, {"From", ONAIR_COL_TEXT},
                                        {"To", ONAIR_COL_TEXT}, {"Detail", ONAIR_COL_TEXT}};
    if (host->table_define) host->table_define(host->ctx, "frames", "M17 activity", 5, cols);
    if (host->status) host->status(host->ctx, "sync", "searching", ONAIR_LAMP_OFF);
    if (host->request_iq) host->request_iq(host->ctx, 0, 240000.0);
    (void)mode_id;
    return s;
}

static void p_destroy(void *inst)
{
    inst_t *s = inst;
    if (!s) return;
    if (s->rx) m17_iq_rx_free(s->rx);
    if (s->voice) m17_voice_free(s->voice);
    free(s);
}

static void p_configure(void *inst, double centre, double rate)
{
    inst_t *s = inst;
    s->centre = centre;
    if (rate != s->rate || !s->rx) { s->rate = rate; rebuild(s); }
}

static void p_process(void *inst, const float *iq, uint32_t n, const OnAirIqMeta *meta)
{
    inst_t *s = inst;
    if (meta && meta->struct_size >= offsetof(OnAirIqMeta, sample_rate) + sizeof(double) && meta->sample_rate != s->rate) {
        s->rate = meta->sample_rate;
        rebuild(s);
    }
    if (s->rx && iq && n) m17_iq_rx_feed(s->rx, iq, n);
}

static void p_tick(void *inst, double now)
{
    inst_t *s = inst;
    if (now - s->last_status < 1.0 || !s->h->status) return;
    s->last_status = now;
    char t[160];
    snprintf(t, sizeof t, "LSF %llu ok / %llu bad, stream frames %llu, packets %llu ok / %llu bad, VD %llu",
             s->lsf_ok, s->lsf_bad, s->stream_frames, s->packets_ok, s->packets_bad, s->vd_msgs);
    s->h->status(s->h->ctx, "counters", t, ONAIR_LAMP_OK);
    if (s->bert_bits) {
        snprintf(t, sizeof t, "%llu bits, %llu errors, BER %.2e (measured, PRBS9)", s->bert_bits, s->bert_errors,
                 (double)s->bert_errors / (double)s->bert_bits);
        s->h->status(s->h->ctx, "bert", t, s->bert_errors ? ONAIR_LAMP_WARN : ONAIR_LAMP_OK);
    }
}

static void p_setting(void *inst, const char *key)
{
    inst_t *s = inst;
    (void)key;
    read_settings(s);
    rebuild(s);
}

static const OnAirPluginVTable VT = {
    sizeof(OnAirPluginVTable), ONAIR_PLUGIN_ABI_VERSION, ONAIR_CAP_IQ_SINK | ONAIR_CAP_TICK | ONAIR_CAP_SETTINGS,
    PLUGIN_ID, p_create, p_destroy, p_configure, p_process, NULL, p_tick, p_setting,
};

ONAIR_EXPORT const OnAirPluginVTable *onair_plugin_entry(uint32_t host_abi_version)
{
    return host_abi_version == ONAIR_PLUGIN_ABI_VERSION ? &VT : NULL;
}
