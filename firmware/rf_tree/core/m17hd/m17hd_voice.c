// SPDX-License-Identifier: MIT
// DM32-M17-Link research: received HD voice to the speaker (m17hd_voice.h)
#include "config.h"
#if CONFIG_M17LINK_HD_RX	// the whole file
#include "m17hd_voice.h"

#include <stddef.h>
#include <string.h>

#include "../dsp/miclimit.h"
#include "../m17/m17Voice.h"
#include "hal_time.h"

#if CONFIG_M17LINK_HD_SERIAL
#ifdef M17HD_HOST_PIPE
#define LOCK()		((void)0)
#define UNLOCK()	((void)0)
#else
#include "FreeRTOS.h"
#include "task.h"
#define LOCK()		taskENTER_CRITICAL()
#define UNLOCK()	taskEXIT_CRITICAL()
#endif
#define LOST(e)		((e)->lost & 1u)
// Written by the receiver's task, read by the host link task with the others held off
static struct {
	bool on, open, cut, late, joined, pair;	// open: its start was told; cut: the session went away under it; joined: on since the middle of a call
	uint8_t tail, told, why;
	uint16_t id, units;			// units of the running call, lost ones too
	uint32_t errs;
	m17hd_id_t who;
} tap;
#else
#define LOST(e)		((e)->lost)
#endif

#define LOAD(x)		__atomic_load_n(&(x), __ATOMIC_ACQUIRE)
#define STORE(x, v)	__atomic_store_n(&(x), (v), __ATOMIC_RELEASE)

static const hal_audio_t *aud;
static m17hd_entry_t *q;
static imbe_mem_t dec;			// pointers into the workspace, set while it is ours
static bool owned;			// radio task: the workspace and the PCM stream are ours
// One producer each: the provider's task moves head, seq and end_seq, the audio callback tail
static uint8_t head, tail, seq, end_seq;
// The callback's
static uint8_t cb_seq, cb_lead;
static bool cb_live, cb_primed, cb_speaker;
static miclimit_t cb_limit;
static uint16_t gain_q8 = MICLIMIT_UNITY;
static bool (*mixer)(int16_t *spk);
static bool cb_mixing;
static m17hd_voice_stats_t stats;

// --- provider's task ---

static void rx_start(const m17hd_id_t *id, bool late, void *ctx)
{
	(void)id;
	(void)late;
	(void)ctx;
#if CONFIG_M17LINK_HD_SERIAL
	tap.who = *id;
	tap.late = late;
	tap.joined = false;
	tap.units = 0;
#endif
	STORE(seq, (uint8_t)(seq + 1));
}

static void rx_voice(const uint8_t (*imbe)[M17HD_IMBE_BYTES], void *ctx)
{
	(void)ctx;
#if CONFIG_M17LINK_HD_SERIAL
	uint32_t sum = m17hd_air_rx()->stats.errs_sum, errs = sum - tap.errs;

	tap.errs = sum;
	tap.units++;
	if ((uint8_t)(head - LOAD(tail)) > M17HD_QUEUE - 2u) {	// whole units only
		stats.dropped += 2;
		return;
	}
#endif
	for (unsigned i = 0; i < 2; i++) {
		uint8_t h = head;

		if ((uint8_t)(h - LOAD(tail)) >= M17HD_QUEUE) {
			stats.dropped++;
			continue;
		}
		m17hd_entry_t *e = &q[h % M17HD_QUEUE];

		e->seq = seq;
		e->lost = imbe == NULL;
#if CONFIG_M17LINK_HD_SERIAL
		// The seven other bits: the unit's corrected channel bits, and its number's low bits
		e->lost |= (uint8_t)((i == 0 ? errs < 127u ? errs : 127u : tap.units - 1u) << 1);
#endif
		if (imbe != NULL)
			memcpy(e->imbe, imbe[i], sizeof e->imbe);
		STORE(head, (uint8_t)(h + 1));
	}
}

static void rx_end(m17hd_end_t why, void *ctx)
{
	(void)why;
	(void)ctx;
#if CONFIG_M17LINK_HD_SERIAL
	tap.why = (uint8_t)why;
#endif
	STORE(end_seq, seq);
}

static const m17hd_hooks_t hooks = { rx_start, rx_voice, rx_end };

const m17hd_hooks_t *m17hd_voice_hooks(void)
{
	return &hooks;
}

#if CONFIG_M17LINK_HD_SERIAL
// --- host link task ---

void m17hd_voice_tap(bool on)
{
	LOCK();
	if (on != tap.on) {
		bool running = q != NULL && end_seq != seq;

		tap.on = on;
		tap.open = tap.cut = false;
		tap.joined = running;
		tap.told = (uint8_t)(seq - running);
		tap.tail = head;
	}
	UNLOCK();
}

static uint8_t *put(uint8_t *p, const void *b, unsigned n)
{
	memcpy(p, b, n);
	return p + n;
}

static uint8_t *put16(uint8_t *p, unsigned v)
{
	*p++ = (uint8_t)(v >> 8);
	*p++ = (uint8_t)v;
	return p;
}

unsigned m17hd_voice_tap_take(uint8_t *out, uint32_t now)
{
	uint8_t *p = out + 1;
	bool stamp = false;

	LOCK();
	if (!tap.on || (q == NULL && !tap.cut)) {
		;
	} else if (tap.cut || (tap.open && tap.told != seq)) {	// its end was not seen in time, or the session is gone
		tap.why = tap.cut ? M17HD_END_RESET : tap.why;
		tap.open = tap.cut = false;
		goto end;
	} else if (!tap.open && tap.told != seq) {
		tap.told = seq;
		tap.open = true;
		out[0] = 0xA1;
		p = put16(p, ++tap.id);
		p = put(p, tap.who.src, 6);
		p = put(p, tap.who.dst, 6);
		*p++ = tap.who.codec;
		*p++ = (uint8_t)(tap.late | tap.joined << 1);
		stamp = true;
	} else if (tap.open) {
		if ((uint8_t)(head - tap.tail) > M17HD_QUEUE - 2u)	// the pair behind that may be under the receiver's pen
			tap.tail = (uint8_t)(head - (M17HD_QUEUE - 2u));
		while (tap.tail != head && q[tap.tail % M17HD_QUEUE].seq != tap.told)
			tap.tail++;
		const m17hd_entry_t *e = &q[tap.tail % M17HD_QUEUE], *f = &q[(uint8_t)(tap.tail + 1u) % M17HD_QUEUE];

		// Two units at a time, then 80 ms of quiet: the line is also the PTT's (docs/fp3/HD_VOICE_SERIAL.md)
		uint8_t n = (uint8_t)(head - tap.tail);

		tap.pair = n >= 4u || (tap.pair && n >= 2u);
		if (tap.pair || (n >= 2u && end_seq == tap.told)) {
			unsigned last = tap.units - 1u;

			out[0] = 0xA2;
			p = put16(p, tap.id);
			p = put16(p, last - ((last - (f->lost >> 1)) & 127u));
			*p++ = LOST(e);
			*p++ = e->lost >> 1;
			p = put(p, e->imbe, M17HD_IMBE_BYTES);
			p = put(p, f->imbe, M17HD_IMBE_BYTES);
			if (LOST(e))
				memset(p - 2 * M17HD_IMBE_BYTES, 0, 2 * M17HD_IMBE_BYTES);
			tap.tail = (uint8_t)(tap.tail + 2u);
		} else if (end_seq == tap.told) {
			tap.open = false;
end:
			out[0] = 0xA3;
			p = put16(p, tap.id);
			p = put16(p, tap.units);
			*p++ = tap.why;
			stamp = true;
		}
	}
	UNLOCK();
	if (stamp) {
		p = put16(p, now >> 16);
		p = put16(p, now);
	}
	return p == out + 1 ? 0 : (unsigned)(p - out);
}
#endif

// --- audio callback ---

static void speaker(bool on)
{
	if (cb_speaker != on) {
		cb_speaker = on;
		if (aud->speaker_pcm != NULL)
			aud->speaker_pcm(on);
	}
}

static void block(int16_t *spk)
{
	uint8_t s = LOAD(seq), t = tail, h = LOAD(head);

	memset(spk, 0, AUDIO_BLOCK_SAMPLES * sizeof *spk);
	if (s != cb_seq) {
		cb_seq = s;
		cb_live = true;
		cb_primed = false;
		imbe_dec_init(&dec);
	}
	while (t != h && q[t % M17HD_QUEUE].seq != cb_seq)
		t++;			// an earlier call's
	STORE(tail, t);
	if (!cb_live)
		return;

	bool ended = LOAD(end_seq) == cb_seq;
	uint8_t n = (uint8_t)(LOAD(head) - t);

	if (n == 0 && ended) {
		STORE(cb_live, false);
		return;
	}
	if (!cb_primed) {
		if (n < M17HD_VOICE_PRIME && !ended)
			return;
		cb_primed = true;
		cb_lead = M17HD_VOICE_LEAD;
		stats.calls++;
	}
	if (cb_lead != 0) {
		cb_lead--;
		return;
	}
	const m17hd_entry_t *e = n != 0 ? &q[t % M17HD_QUEUE] : NULL;
	bool lost = e == NULL || LOST(e);

	if (e == NULL)
		stats.underruns++;
	// The channel code's error count says whether a frame is used at all; the codec's own rules for P25's codes
	// (smoothing, the 8.5 % mute) have nothing to work on here
	uint32_t t0 = hal_micros();
	int run = imbe_dec_frame(&dec, lost ? imbe_silence : e->imbe, lost ? IMBE_ERRS_LOST : IMBE_ERRS(0, 0, 0), spk);
	uint32_t us = hal_micros() - t0;

	m17hd_time_add(&stats.decode, us);
	stats.late += us >= AUDIO_BLOCK_MS * 1000u;
	if (e != NULL)
		STORE(tail, (uint8_t)(t + 1));
	if (run != 0)
		stats.concealed++;
	else
		stats.frames++;
}

void m17hd_voice_block(const int16_t *mic, int16_t *spk, void *ctx)
{
	(void)mic;
	(void)ctx;
	block(spk);

	bool voice = cb_live && cb_primed;
	bool (*mix)(int16_t *) = LOAD(mixer);

	miclimit_play_block(&cb_limit, LOAD(gain_q8), voice, spk, AUDIO_BLOCK_SAMPLES);
	bool on = mix != NULL && mix(spk);

	STORE(cb_mixing, on);
	speaker(voice || on);
}

// --- radio task ---

void m17hd_imbe_map(imbe_mem_t *d, m17hd_codec_mem_t *m)
{
	d->s = &m->st;
	d->p = &m->pr;
	d->mbe.s = &m->ms;
	d->mbe.prev = &m->prev;
	d->mbe.cur = &m->cur;
	d->mbe.buf = m->buf;
}

static void give_back(void)
{
	if (!owned)
		return;
	aud->stop();			// the callback has returned for the last time
	if (aud->speaker_pcm != NULL)
		aud->speaker_pcm(false);
	owned = false;
	m17VoiceBenchLeave();		// Codec 2 starts its decoder afresh
}

void m17hd_voice_init(const hal_audio_t *audio)
{
	aud = audio;
}

void m17hd_voice_begin(m17hd_entry_t *queue)
{
	head = tail = seq = end_seq = cb_seq = 0;
#if CONFIG_M17LINK_HD_SERIAL
	tap.tail = tap.told = 0;
	tap.errs = 0;
	tap.joined = false;
#endif
	cb_live = cb_primed = cb_speaker = cb_mixing = false;
	q = queue;
}

void m17hd_voice_end(void)
{
	give_back();
#if CONFIG_M17LINK_HD_SERIAL
	tap.cut = tap.open;
#endif
	q = NULL;
}

#if CONFIG_M17LINK_HD_TX
void m17hd_voice_halt(void)
{
	if (q == NULL)
		return;
	give_back();
	cb_live = cb_primed = false;
	STORE(cb_seq, LOAD(seq));
	STORE(tail, LOAD(head));
}
#endif

bool m17hd_voice_poll(m17hd_codec_mem_t *workspace)
{
	if (q == NULL || aud == NULL || aud->start == NULL || aud->stop == NULL)
		return false;
	if (owned) {
		if (!LOAD(cb_live) && LOAD(cb_seq) == LOAD(seq) && LOAD(head) == LOAD(tail) && !LOAD(cb_mixing))
			give_back();
		return owned;
	}
	if (LOAD(head) == LOAD(tail))
		return false;
	if (m17VoiceStreaming() || !m17VoiceBenchEnter()) {
		stats.busy++;		// M17's last blocks are still playing, or the bench runs: the queue holds 320 ms
		return false;
	}
	m17hd_imbe_map(&dec, workspace);
	cb_speaker = false;
	miclimit_reset(&cb_limit, LOAD(gain_q8));
	owned = true;
	if (!aud->start(m17hd_voice_block, NULL)) {
		owned = false;
		m17VoiceBenchLeave();
	}
	return owned;
}

bool m17hd_voice_streaming(void)
{
	return owned;
}

void m17hd_voice_set_mixer(bool (*mix)(int16_t *spk))
{
	STORE(mixer, mix);
}

void m17hd_voice_set_gain(uint16_t q8)
{
	STORE(gain_q8, q8);
}

const m17hd_voice_stats_t *m17hd_voice_stats(void)
{
	return &stats;
}
#endif
