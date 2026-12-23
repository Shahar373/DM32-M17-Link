// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3: the HD frame source behind M17's transmit engine (m17hd_tx.h)
#include "config.h"
#if CONFIG_M17LINK_HD_TX	// the whole file
#include "m17hd_tx.h"

#include <string.h>

#include "../m17/m17Voice.h"
#include "../m17/m17_engine.h"
#include "hal_time.h"
#include "m17hd_frame.h"

enum { NOTHING, VOICE, BURST };

static struct {
	uint8_t what;
	uint8_t head;			// voice: header copies sent
	uint8_t drain;
	bool ended;			// the end word was given
	uint8_t n, i;			// burst
	const uint8_t *frames, *headers;
	uint8_t hdr[30], rec[15];
	uint32_t count;			// voice frames sent
#if CONFIG_M17LINK_HD_SERIAL
	const uint8_t *live;		// voice: a computer's call; NULL: the microphone's
	uint8_t gap;
#endif
} tx;
static uint8_t queue[M17_VOICE_TX_QUEUE][M17HD_IMBE_BYTES];
static imbe_enc_mem_t enc;
static uint16_t session;
static m17hd_tx_stats_t stats;

static void bytes6(uint8_t b[6], uint64_t v)
{
	for (unsigned i = 6; i-- > 0; v >>= 8)
		b[i] = (uint8_t)v;
}

void m17hd_tx_voice(uint64_t own, uint64_t dst)
{
	uint8_t s[6], d[6];

	if (session == 0)
		session = (uint16_t)(hal_micros() | 1u);
	memset(&tx, 0, sizeof tx);
	bytes6(s, own);
	bytes6(d, dst);
	m17hd_voice_header(tx.hdr, tx.rec, d, s, session++);
	tx.what = VOICE;
	stats.calls++;
}

#if CONFIG_M17LINK_HD_SERIAL
m17hd_live_t m17hd_live;

void m17hd_tx_live(uint64_t own, uint64_t dst, const uint8_t *ring)
{
	m17hd_tx_voice(own, dst);
	tx.live = ring;
}

static bool live(const uint8_t *pair[2], bool stop)
{
	m17hd_live_t *l = &m17hd_live;
	uint16_t got = l->got, total = __atomic_load_n(&l->total, __ATOMIC_ACQUIRE);
	bool have = got != __atomic_load_n(&l->put, __ATOMIC_ACQUIRE);

	if (have) {
		pair[0] = tx.live + got % M17HD_LIVE_RING * M17HD_LIVE_UNIT;
		pair[1] = pair[0] + M17HD_IMBE_BYTES;
		tx.gap = 0;
		got++;
	} else if (!stop && got < total) {
		l->filled += l->filled != 0xFFu;
		tx.gap++;
	}
	l->frames++;
	if (stop || got >= total)
		return true;
	l->why = tx.gap >= M17HD_LIVE_GAP ? M17HD_LIVE_LATE : tx.count + 1u >= M17HD_LIVE_MAX ? M17HD_LIVE_LONG : M17HD_LIVE_OK;
	return l->why != M17HD_LIVE_OK;
}
#endif

void m17hd_tx_burst(const uint8_t *frames, const uint8_t *headers, uint8_t n)
{
	memset(&tx, 0, sizeof tx);
	tx.frames = frames;
	tx.headers = headers;
	tx.n = n;
	tx.what = n != 0 ? BURST : NOTHING;
	stats.bursts++;
}

static void word(uint8_t *out, uint16_t w)
{
	out[0] = (uint8_t)(w >> 8);
	out[1] = (uint8_t)w;
}

static void voice(uint8_t out[48], bool stop)
{
	const uint8_t *pair[2] = { imbe_silence, imbe_silence };
	uint8_t at;
	bool last = stop;

#if CONFIG_M17LINK_HD_SERIAL
	if (tx.live != NULL) {
		last = live(pair, stop);
		word(out, M17HD_SYNC_VOICE);
		m17hd_code_voice(pair, m17hd_voice_sig(tx.rec, tx.count, last), out + 2);
		if (pair[0] != imbe_silence)
			__atomic_store_n(&m17hd_live.got, (uint16_t)(m17hd_live.got + 1u), __ATOMIC_RELEASE);
		goto sent;
	}
#endif
	// The engine's rule for M17 (m17_engine.c): speech that was captured before the release still goes out
	if (last && tx.drain < M17_TX_DRAIN_FRAMES && m17VoiceHooks()->tx_voice_more(NULL)) {
		last = false;
		tx.drain++;
	}
	bool got = m17VoiceTxPair(&at);

	if (got) {
		pair[0] = queue[at];
		pair[1] = queue[at + 1u];
	} else if (tx.count > 1u && !stop) {
		stats.underruns++;	// not before the first pair: the encoder's start and the microphone's take two frames
	}
	word(out, M17HD_SYNC_VOICE);
	m17hd_code_voice(pair, m17hd_voice_sig(tx.rec, tx.count, last), out + 2);
	if (got)
		m17VoiceTxPairDone();
#if CONFIG_M17LINK_HD_SERIAL
sent:
#endif
	tx.count++;
	stats.frames++;
	if (last)
		tx.what = NOTHING;	// the end word is next
}

bool m17hd_tx_frame(uint8_t out[48], bool stop, void *ctx)
{
	uint32_t t = hal_micros();

	(void)ctx;
	if (tx.what == VOICE && tx.head < 2) {
		tx.head++;
		word(out, M17HD_SYNC_HEADER);
		m17hd_code_header(tx.hdr, out + 2);
	} else if (tx.what == VOICE) {
		voice(out, stop);
	} else if (tx.what == BURST && tx.i < tx.n && !stop) {
		word(out, m17hd_bit(tx.headers, tx.i) ? M17HD_SYNC_HEADER : M17HD_SYNC_DATA);
		memcpy(out + 2, tx.frames + tx.i * M17HD_CODED_BYTES, M17HD_CODED_BYTES);
		tx.i++;
	} else if (!tx.ended) {
		for (unsigned i = 0; i < 48; i += 2)
			word(out + i, M17HD_SYNC_EOT);
		tx.ended = true;
		tx.what = NOTHING;
		return true;
	} else {
		return false;
	}
	m17hd_time_add(&stats.build, hal_micros() - t);
	return true;
}

void m17hd_tx_encoder(m17hd_enc_mem_t *m)
{
	enc = (imbe_enc_mem_t){ .s = &m->c.st.q, .est = &m->est, .p = &m->c.pr, .buf = m->c.buf };
	imbe_enc_init(&enc);
}

void m17hd_tx_encode(const int16_t *pcm, uint8_t slot)
{
	uint8_t discarded[M17HD_IMBE_BYTES];
	uint32_t t = hal_micros();

	imbe_enc_frame(&enc, pcm, slot < M17_VOICE_TX_QUEUE ? queue[slot] : discarded);
	t = hal_micros() - t;
	m17hd_time_add(&stats.encode, t);
	stats.late += t >= 10000u;
}

const m17hd_tx_stats_t *m17hd_tx_stats(void) { return &stats; }
#endif
