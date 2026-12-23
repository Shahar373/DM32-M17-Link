// SPDX-License-Identifier: MIT
// HOST ONLY: the radio's receive chain on this computer: discriminator samples at 8 kHz -> RadioFoundry's soft modem ->
// its framer in the combined M17 + HD mode -> M17's receiver or the HD one -> the HD voice module and the IMBE decoder ->
// PCM. Everything but this file's fakes (clock, audio device, Codec 2's claim) is the source the firmware compiles.
#include "config.h"

#include <string.h>

#include "air/air_framer.h"
#include "air/air_softmodem.h"
#include "m17/m17_engine.h"
#include "m17/m17_rx.h"
#include "m17hd_air.h"
#include "m17hd_bench.h"
#include "m17hd_voice.h"
#if CONFIG_M17LINK_HD_DATA
#include "m17hd_data.h"
#include "m17hd_raw.h"
#include "m17hd_self.h"
#endif

// --- the fakes ---
static uint32_t now_us;
uint32_t hal_micros(void) { return now_us; }
uint32_t hal_cycles(void) { return now_us; }
uint32_t hal_millis(void) { return now_us / 1000u; }
static bool m17_playing, codec_taken;
static unsigned enters, leaves, both;
bool m17VoiceStreaming(void) { return m17_playing; }
bool m17VoiceBenchEnter(void)
{
	if (codec_taken || m17_playing)
		return false;
	enters++;
	return codec_taken = true;
}
void m17VoiceBenchLeave(void)
{
	leaves++;
	codec_taken = false;
}
static audio_block_cb_t cb;
static bool spk;
static bool a_start(audio_block_cb_t c, void *ctx) { (void)ctx; cb = c; return true; }
static void a_stop(void) { cb = NULL; }
static void a_spk(bool on) { spk = on; }
static const hal_audio_t audio = { .start = a_start, .stop = a_stop, .speaker_pcm = a_spk };

// --- what came out ---
enum { M_START = 1, M_LSF, M_VOICE, M_BAD, M_LOST, M_END, M_PACKET, H_START = 20, H_LATE, H_END };
typedef struct {
	int32_t kind, arg;
	uint8_t data[56];
} pipe_event_t;
#define EV_MAX	20000u
static pipe_event_t ev[EV_MAX];
static unsigned n_ev;
static void add(int kind, int arg, const void *data, unsigned len)
{
	if (n_ev == EV_MAX)
		return;
	pipe_event_t *e = &ev[n_ev++];

	memset(e, 0, sizeof *e);
	e->kind = kind;
	e->arg = arg;
	if (data != NULL)
		memcpy(e->data, data, len < sizeof e->data ? len : sizeof e->data);
}
static void rx_start(const m17_rx_t *rx, void *c) { (void)c; add(M_START, rx->crc_ok, rx->lsf, 30); }
static void rx_update(const m17_rx_t *rx, void *c) { (void)c; add(M_LSF, 0, rx->lsf, 30); }
static void rx_lost(void *c) { (void)c; add(M_LOST, 0, NULL, 0); }
static void rx_end(void *c) { (void)c; add(M_END, 0, NULL, 0); }
static void rx_packet(const uint8_t *d, uint16_t n, void *c) { (void)c; add(M_PACKET, n, d, n); }
static void rx_voice_fec(const uint8_t *v, uint16_t fn, int errs, bool lich, void *c)
{
	(void)c;
	(void)lich;
	add(errs >= 0 ? M_VOICE : M_BAD, errs >= 0 ? fn : errs, v, v != NULL ? 16 : 0);
}
static const m17_engine_hooks_t m17_hooks = { .rx_start = rx_start, .rx_update = rx_update, .rx_lost = rx_lost, .rx_end = rx_end,
					       .rx_packet = rx_packet, .rx_voice_fec = rx_voice_fec };

// --- the session ---
static struct {
	m17_rx_t rx;
	air_framer_t fr;
	air_softmodem_t modem;
	uint8_t hard[(M17_FRAME_SYMS + 3) / 4];
	int8_t soft[M17_FRAME_SYMS];
	m17hd_session_t hd;
	struct {
		uint32_t before[8];
		m17hd_codec_mem_t m;
		uint32_t after[8];
	} ws;
} s;
static bool combined, was_call;
#if CONFIG_M17LINK_HD_DATA
// What the shared block lends (guarded): kept over close and open, as in the radio, until hd_pipe_data(0)
static struct {
	uint32_t before[8];
	m17hd_data_t d;
	uint32_t after[8];
} lent;
static bool data_on;
static uint64_t own;
#endif

static void track(void)
{
	const m17hd_rx_t *h = m17hd_air_rx();

	if (h == NULL || h->in_call == was_call)
		return;
	was_call = h->in_call;
	add(was_call ? (h->late ? H_LATE : H_START) : H_END, h->id.codec, &h->id, 12);
}

static void chunk(const air_chunk_t *c, void *ctx)
{
	air_framer_rx(ctx, c);
	track();
	both += s.rx.in_call && s.hd.rx.in_call;
}

int hd_pipe_open(int with_hd, unsigned counts_per_khz)
{
	const air_mode_t *mode = with_hd ? &m17hd_air_mode : &m17_air_mode;
#if CONFIG_M17LINK_HD_DATA
	if (with_hd && data_on)
		mode = &m17hd_data_air_mode;
#endif

	memset(&s, 0, sizeof s);
	memset(s.ws.before, 0xA5, sizeof s.ws.before);
	memset(s.ws.after, 0xA5, sizeof s.ws.after);
	n_ev = enters = leaves = both = 0;
	was_call = m17_playing = codec_taken = false;
	cb = NULL;
	combined = with_hd;
	now_us = now_us < 1000000 ? 1000000 : now_us;
	m17_rx_init(&s.rx, &m17_hooks, NULL);
	if (with_hd) {
		m17hd_voice_init(&audio);
		m17hd_air_begin(&s.hd, s.soft);
#if CONFIG_M17LINK_HD_DATA
		if (data_on) {
			m17hd_data_station(&lent.d, own);
			m17hd_air_data(&s.hd, &lent.d);
		}
#endif
	}
	air_framer_init(&s.fr, mode, &s.rx, s.hard, s.soft, M17_FRAME_SYMS);
	return air_softmodem_rx_open(&s.modem, &mode->profile, 8000, (uint16_t)counts_per_khz, 0, chunk, &s.fr);
}

void hd_pipe_close(void)
{
	if (combined)
		m17hd_air_end();
	track();
}

void hd_pipe_retune(void)
{
	air_softmodem_rx_reset(&s.modem);
	m17_rx_reset(&s.rx);
	m17hd_air_retuned();
	air_framer_rx_reset(&s.fr);
	track();
}

void hd_pipe_m17_playing(int on) { m17_playing = on; }

// n samples in 20 ms steps; pcm (160 per step, may be NULL) gets what the speaker would. Returns the steps
unsigned hd_pipe_run(const int16_t *x, unsigned n, int16_t *pcm)
{
	unsigned k = 0;

	for (unsigned at = 0; at + 160 <= n; at += 160, k++) {
		int16_t out[AUDIO_BLOCK_SAMPLES] = { 0 };

		air_softmodem_rx(&s.modem, x + at, 80, now_us);
		air_softmodem_rx(&s.modem, x + at + 80, 80, now_us + 10000);
		now_us += 20000;
		if (combined)
			(void)m17hd_voice_poll(&s.ws.m);
		if (cb != NULL)
			cb(NULL, out, NULL);
		if (!spk)
			memset(out, 0, sizeof out);
		if (pcm != NULL)
			memcpy(pcm + 160 * k, out, sizeof out);
	}
	return k;
}

unsigned hd_pipe_events(pipe_event_t *out, unsigned max)
{
	unsigned n = n_ev < max ? n_ev : max;

	memcpy(out, ev, n * sizeof *out);
	return n;
}
const m17hd_rx_stats_t *hd_pipe_rx_stats(void) { return &s.hd.rx.stats; }
const m17hd_voice_stats_t *hd_pipe_voice_stats(void) { return m17hd_voice_stats(); }
// 0 codec claims, 1 releases, 2 chunks with both calls open, 3 guard words intact, 4 HD workspace bytes, 5 session bytes
unsigned hd_pipe_info(int which)
{
	bool ok = true;

	for (unsigned i = 0; i < 8; i++)
		ok = ok && s.ws.before[i] == 0xA5A5A5A5u && s.ws.after[i] == 0xA5A5A5A5u;
	return which == 0 ? enters : which == 1 ? leaves : which == 2 ? both : which == 3 ? ok :
	       which == 4 ? (unsigned)sizeof(m17hd_codec_mem_t) : (unsigned)sizeof(m17hd_session_t);
}

// The codec alone, through the module's own mapping: 8 kHz PCM to 11-byte frames and back
unsigned hd_pipe_imbe(const int16_t *pcm, unsigned frames, uint8_t *bits, int16_t *out)
{
	static m17hd_bench_mem_t m;
	imbe_mem_t d;

	m17hd_imbe_map(&d, &m.c);
	const imbe_enc_mem_t e = { .s = &m.c.st.q, .est = &m.est, .p = &m.c.pr, .buf = m.c.buf };

	imbe_enc_init(&e);
	for (unsigned i = 0; i < frames; i++)
		imbe_enc_frame(&e, pcm + 160 * i, bits + 11 * i);
	imbe_dec_init(&d);
	for (unsigned i = 0; i < frames; i++)
		imbe_dec_frame(&d, bits + 11 * i, IMBE_ERRS(0, 0, 0), out + 160 * i);
	return frames;
}

void hd_pipe_bench(uint32_t out[3])
{
	static m17hd_bench_mem_t m;
	static m17hd_work_t w;

	m17hd_bench_run(&m, &w);
	out[0] = m17hd_bench.bits_crc;
	out[1] = m17hd_bench.pcm_crc;
	out[2] = m17hd_bench.vit_ok;
}

// A standard M17 transmission by RadioFoundry's own engine, as dibits: voice (pairs x 16 bytes) or one packet
static const uint8_t *tx_v;
static unsigned tx_left;
static m17_engine_t *tx_e;
static bool tx_voice(uint8_t c2[2][8], void *ctx)
{
	(void)ctx;
	memcpy(c2, tx_v, 16);
	tx_v += 16;
	if (--tx_left == 0)
		m17_engine_tx_stop(tx_e);
	return true;
}
unsigned hd_pipe_m17(uint64_t dst, uint64_t src, int packet, const uint8_t *data, unsigned n, uint8_t *syms, unsigned max)
{
	static m17_engine_t e;
	m17_engine_cfg_t cfg = { .own = src, .dst = dst, .tx_kind = packet ? M17_TX_PACKET : M17_TX_VOICE };
	m17_engine_hooks_t h = { .tx_voice = tx_voice };
	uint8_t b[48];
	unsigned at = 0, got;

	tx_v = data;
	tx_left = n / 16;
	tx_e = &e;
	m17_engine_init(&e, &cfg, &h, NULL);
	if (!m17_engine_tx_start(&e, 5, packet ? data : NULL, packet ? (uint16_t)n : 0))
		return 0;
	while ((got = m17_engine_tx_read(&e, b, sizeof b)) != 0)
		for (unsigned i = 0; i < got * 4 && at < max; i++)
			syms[at++] = (b[i / 4] >> (6 - 2 * (i & 3))) & 3;
	return at;
}

#if CONFIG_M17LINK_HD_DATA
// HD DATA on (this station's address) or off; between hd_pipe_close and hd_pipe_open only
void hd_pipe_data(int on, uint64_t me)
{
	own = me;
	if (on && !data_on) {
		memset(&lent, 0, sizeof lent);
		memset(lent.before, 0xA5, sizeof lent.before);
		memset(lent.after, 0xA5, sizeof lent.after);
		m17hd_data_open(&lent.d);
	} else if (!on && data_on) {
		m17hd_data_close();
	}
	data_on = on != 0;
}
int hd_pipe_mail(uint8_t src[6], uint8_t *obj)
{
	m17hd_mail_t m;

	if (!m17hd_data_take(&m))
		return 0;
	memcpy(src, m.src, 6);
	memcpy(obj, m.obj, m.n);
	return m.n;
}
const m17hd_data_stats_t *hd_pipe_data_stats(void) { return m17hd_data_stats(); }
void hd_pipe_raw_feed(const uint8_t *p, unsigned n) { m17hd_raw_feed(p, n, now_us / 1000u); }
unsigned hd_pipe_raw_next(uint8_t *out, unsigned max) { return (unsigned)m17hd_raw_next(out, max, now_us / 1000u); }
void hd_pipe_raw_stop(void) { m17hd_raw_stop(); }
void hd_pipe_wait(unsigned ms) { now_us += ms * 1000u; }
// 0 the self-test's memory, 1 HD DATA's, 2 guard words intact, 3 the mailbox
unsigned hd_pipe_lab(int which)
{
	bool ok = true;

	for (unsigned i = 0; i < 8; i++)
		ok = ok && lent.before[i] == 0xA5A5A5A5u && lent.after[i] == 0xA5A5A5A5u;
	return which == 0 ? (unsigned)sizeof(m17hd_self_mem_t) : which == 1 ? (unsigned)sizeof(m17hd_data_t) :
	       which == 2 ? ok : (unsigned)(M17HD_MAIL * sizeof(m17hd_mail_t));
}
unsigned hd_pipe_self(uint32_t out[4])
{
	static m17hd_self_mem_t m;
	unsigned n = 1;

	memset(&m, 0, sizeof m);
	m17hd_self_start(&m);
	while (m17hd_self_step())
		n++;
	const m17hd_self_t *r = m17hd_self();

	out[0] = r->pass;
	out[1] = r->bits_crc;
	out[2] = r->pcm_crc;
	out[3] = r->done && !r->running && r->percent == 100;
	return n;
}
#endif
