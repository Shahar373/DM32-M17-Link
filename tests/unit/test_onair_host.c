/* SPDX-License-Identifier: MIT
 * A minimal stand-in for an OnAir SDR host: loads the plugin through the real ABI header
 * (dlopen + onair_plugin_entry), feeds synthetic IQ and checks what the plugin reports.
 * This verifies our use of the ABI; it is NOT a test inside OnAir itself. */
#include <dlfcn.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "onair_plugin.h"
#include "m17link/m17.h"
#include "m17link/tx.h"
#include "m17link/voice.h"

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

static int rows, tables, events_lsf, events_packet, logs_result;
static char last_detail[256], last_result[300], status_station[64];
static double requested_rate;

static void h_log(void *c, int32_t l, const char *m) { (void)c; printf("  [plugin log %d] %s\n", l, m); }
static int32_t h_text(void *c, const char *k, char *o, uint32_t cap) { (void)c; (void)k; if (cap) o[0] = 0; return -1; }
static double h_num(void *c, const char *k, double d) { (void)c; (void)k; return d; }
static int32_t h_flag(void *c, const char *k, int32_t d) { (void)c; (void)k; return d; }
static int32_t h_req(void *c, double cf, double sr) { (void)c; (void)cf; requested_rate = sr; return 0; }
static int32_t h_tdef(void *c, const char *id, const char *t, uint32_t n, const OnAirColumn *cols) { (void)c; (void)t; (void)cols; tables++; return strcmp(id, "frames") == 0 && n == 5 ? 0 : -1; }
static int32_t h_trow(void *c, const char *id, uint32_t n, const OnAirCell *cells)
{ (void)c; (void)id; rows++; if (n == 5 && cells[4].s) snprintf(last_detail, sizeof last_detail, "%s", cells[4].s); return 0; }
static int32_t h_tclr(void *c, const char *id) { (void)c; (void)id; return 0; }
static int32_t h_status(void *c, const char *k, const char *t, int32_t lamp) { (void)c; (void)lamp; if (!strcmp(k, "station")) snprintf(status_station, sizeof status_station, "%s", t); return 0; }
static int32_t h_rlog(void *c, const char *l) { (void)c; logs_result++; snprintf(last_result, sizeof last_result, "%s", l); return 0; }
static int32_t h_plot(void *c, const char *a, const char *b, int32_t k, const float *d, uint32_t n, double x0, double dx) { (void)c; (void)a; (void)b; (void)k; (void)d; (void)n; (void)x0; (void)dx; return 0; }
static int32_t h_img(void *c, const char *a, int32_t f, uint32_t w, uint32_t h, const uint8_t *d, uint32_t s) { (void)c; (void)a; (void)f; (void)w; (void)h; (void)d; (void)s; return 0; }
static int32_t h_map(void *c, const char *a, const char *b, double la, double lo) { (void)c; (void)a; (void)b; (void)la; (void)lo; return 0; }
static int32_t h_emit(void *c, const char *t, uint32_t n, const OnAirField *f) { (void)c; (void)n; (void)f; if (!strcmp(t, "m17.lsf")) events_lsf++; if (!strcmp(t, "m17.packet")) events_packet++; return 0; }
static unsigned long audio_samples, audio_nonzero;
static int32_t h_audio(void *c, const float *p, uint32_t n, double r)
{ (void)c; if (r == 8000.0) { audio_samples += n; for (uint32_t i = 0; i < n; i++) audio_nonzero += p[i] != 0.0f; } return 0; }
static int32_t h_dir(void *c, char *o, uint32_t cap) { (void)c; (void)o; (void)cap; return -1; }

int main(int argc, char **argv)
{
    const char *path = argc > 1 ? argv[1] : "plugins/onair/m17link-m17.so";
    void *so = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!so) { printf("cannot load %s: %s\n", path, dlerror()); return 1; }
    onair_plugin_entry_fn entry = (onair_plugin_entry_fn)dlsym(so, "onair_plugin_entry");
    CHECK(entry != NULL);
    CHECK(entry(2) == NULL);                       /* refuses an unknown ABI */
    const OnAirPluginVTable *vt = entry(ONAIR_PLUGIN_ABI_VERSION);
    CHECK(vt && vt->abi_version == 1 && vt->struct_size == sizeof(OnAirPluginVTable));
    CHECK(strcmp(vt->id, "m17link-m17") == 0);
    CHECK((vt->caps & ONAIR_CAP_IQ_SINK) && vt->process_iq && vt->create && vt->destroy);
    /* the same checks OnAir's loader makes (per the audit of core/src/plugin/loader.cpp) */
    CHECK(vt->struct_size >= offsetof(OnAirPluginVTable, process_iq));

    OnAirHostApi h = {sizeof h, ONAIR_PLUGIN_ABI_VERSION, 0, NULL, h_log, h_text, h_num, h_flag, h_req, h_tdef, h_trow,
                      h_tclr, h_status, h_rlog, h_plot, h_img, h_map, h_emit, h_audio, h_dir};
    void *inst = vt->create(&h, "m17");
    CHECK(inst != NULL && tables == 1 && requested_rate == 240000.0);

    /* synthetic SMS packet at 240 kS/s, +15 kHz from the centre, plugin offset setting 0 -> tune via setting */
    const double fs = 240000.0;
    uint8_t lsf[30] = {0};
    uint64_t dst = M17_ADDR_BROADCAST_VALUE, src;
    m17_addr_encode("W1AW", &src);
    m17_addr_to_bytes(dst, lsf); m17_addr_to_bytes(src, lsf + 6);
    lsf[13] = 0x02;
    uint16_t c = m17_crc16(lsf, 28); lsf[28] = (uint8_t)(c >> 8); lsf[29] = (uint8_t)c;
    const char msg[] = "\x05" "Hello OnAir host";
    static int8_t syms[192 * 10];
    size_t ns = m17_tx_packet_symbols(lsf, (const uint8_t *)msg, sizeof msg, syms, sizeof syms);
    CHECK(ns > 0);
    size_t nb = (ns + 8) * 50;                    /* 50 samples/symbol at 240 kS/s */
    float *bb = calloc(nb, sizeof *bb), *iq = calloc(2 * (nb + 2 * 48000), sizeof *iq);
    CHECK(m17_modulate_baseband(syms, ns, 50, bb, nb) == nb);
    double ph = 0;
    m17_fm_iq(bb, nb, fs, 0.0, &ph, iq + 2 * 48000);
    for (size_t i = 0; i < 48000; i++) { iq[2 * i] = 1.0f; iq[2 * (nb + 48000 + i)] = 1.0f; }  /* idle carrier */
    vt->configure(inst, 433475000.0, fs);
    OnAirIqMeta meta = {sizeof meta, 433475000.0, fs, 0, 0};
    size_t total = nb + 2 * 48000;
    for (size_t off = 0; off < total; off += 4096) {
        uint32_t n = (uint32_t)(total - off < 4096 ? total - off : 4096);
        meta.first_sample_index = off;
        vt->process_iq(inst, iq + 2 * off, n, &meta);
    }
    if (vt->tick) vt->tick(inst, 1e9);
    printf("  rows %d, last detail '%s', result '%s', station '%s'\n", rows, last_detail, last_result, status_station);
    CHECK(events_lsf == 1 && events_packet == 1 && logs_result == 1);
    CHECK(strcmp(last_result, "W1AW -> @ALL: Hello OnAir host") == 0);
    CHECK(strcmp(status_station, "W1AW -> @ALL") == 0);
    free(bb); free(iq);

    /* Voice: a 3200 stream of 50 frames (2 s). Every frame must reach OnAir's audio output, 320 samples each; one
     * frame cut out of the IQ must be concealed in place, not dropped. Needs libcodec2 (M17LINK_CODEC2) */
    if (m17_voice_load(NULL) == 0) {
        enum { NF = 50 };
        uint8_t vl[30] = {0}, pay[NF * 16];
        m17_addr_to_bytes(dst, vl); m17_addr_to_bytes(src, vl + 6);
        vl[13] = 0x05;                                     /* stream, voice 3200 */
        uint16_t vc = m17_crc16(vl, 28); vl[28] = (uint8_t)(vc >> 8); vl[29] = (uint8_t)vc;
        m17_voice_t *ve = m17_voice_new(3200);
        CHECK(ve != NULL);
        int16_t pcm[M17_VOICE_SAMPLES];
        for (int k = 0; k < NF; k++) {
            for (int i = 0; i < M17_VOICE_SAMPLES; i++)
                pcm[i] = (int16_t)(8000 * sin(2 * M_PI * 220 * (k * M17_VOICE_SAMPLES + i) / 8000.0));
            m17_voice_encode(ve, pcm, NULL, pay + 16 * k);
        }
        m17_voice_free(ve);
        static int8_t vs[(NF + 4) * 192];
        size_t vn = m17_tx_stream_symbols(vl, pay, NF, vs, sizeof vs);
        CHECK(vn > 0);
        /* frame 20 (LSF is frame 0 of the symbols, preamble before it) is replaced by noise-like zeros */
        size_t cut0 = (size_t)(192 * (1 + 1 + 20)), cut1 = cut0 + 192;
        for (size_t i = cut0; i < cut1 && i < vn; i++) vs[i] = (int8_t)((i * 7) % 3 == 0 ? 3 : -1);
        size_t vb = (vn + 8) * 50;
        float *b2 = calloc(vb, sizeof *b2), *q2 = calloc(2 * (vb + 2 * 48000), sizeof *q2);
        CHECK(m17_modulate_baseband(vs, vn, 50, b2, vb) == vb);
        ph = 0;
        m17_fm_iq(b2, vb, fs, 0.0, &ph, q2 + 2 * 48000);
        for (size_t i = 0; i < 48000; i++) { q2[2 * i] = 1.0f; q2[2 * (vb + 48000 + i)] = 1.0f; }
        size_t tot2 = vb + 2 * 48000;
        for (size_t off = 0; off < tot2; off += 4096) {
            uint32_t n = (uint32_t)(tot2 - off < 4096 ? tot2 - off : 4096);
            meta.first_sample_index = total + off;
            vt->process_iq(inst, q2 + 2 * off, n, &meta);
        }
        printf("  voice: %lu samples to OnAir's audio (%lu not zero), %d frames sent\n", audio_samples, audio_nonzero, NF);
        CHECK(audio_samples == (unsigned long)NF * M17_VOICE_SAMPLES);   /* the cut frame is concealed in place */
        CHECK(audio_nonzero > audio_samples / 2);
        free(b2); free(q2);
    } else {
        printf("  voice: libcodec2 not found, voice output not checked (set M17LINK_CODEC2)\n");
    }
    vt->destroy(inst);
    dlclose(so);
    printf("onair host: %d checks, %d failures\n", checks, fails);
    return fails ? 1 : 0;
}
