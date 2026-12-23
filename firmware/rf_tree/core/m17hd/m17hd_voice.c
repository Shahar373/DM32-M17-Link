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
	STORE(seq, (uint8_t)(seq + 1));
}

static void rx_voice(const uint8_t (*imbe)[M17HD_IMBE_BYTES], void *ctx)
{
	(void)ctx;
	for (unsigned i = 0; i < 2; i++) {
		uint8_t h = head;

		if ((uint8_t)(h - LOAD(tail)) >= M17HD_QUEUE) {
			stats.dropped++;
			continue;
		}
		m17hd_entry_t *e = &q[h % M17HD_QUEUE];

		e->seq = seq;
		e->lost = imbe == NULL;
		if (imbe != NULL)
			memcpy(e->imbe, imbe[i], sizeof e->imbe);
		STORE(head, (uint8_t)(h + 1));
	}
}

static void rx_end(m17hd_end_t why, void *ctx)
{
	(void)why;
	(void)ctx;
	STORE(end_seq, seq);
}

static const m17hd_hooks_t hooks = { rx_start, rx_voice, rx_end };

const m17hd_hooks_t *m17hd_voice_hooks(void)
{
	return &hooks;
}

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
	bool lost = e == NULL || e->lost;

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
	cb_live = cb_primed = cb_speaker = cb_mixing = false;
	q = queue;
}

void m17hd_voice_end(void)
{
	give_back();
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
