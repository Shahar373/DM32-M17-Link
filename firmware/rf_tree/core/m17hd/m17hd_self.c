// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3 laboratory: the offline self-test (m17hd_self.h)
#include "config.h"
#if CONFIG_M17LINK_HD_SELF	// the whole file
#include "m17hd_self.h"

#include <string.h>

#include "m17hd_frame.h"
#include "m17hd_synth.h"
#include "hal_time.h"
#ifdef M17HD_HOST_PIPE
static uint32_t stack_free(void) { return 0; }
#else
#include "FreeRTOS.h"
#include "task.h"
static uint32_t stack_free(void) { return (uint32_t)uxTaskGetStackHighWaterMark(NULL) * sizeof(StackType_t); }
#endif

#define PAIRS		(M17HD_SELF_FRAMES / 2u)
#define AT_DEC		M17HD_SELF_FRAMES
#define AT_VOICE	(2u * M17HD_SELF_FRAMES)		// two headers, then the pairs
#define AT_DATA		(AT_VOICE + 2u + PAIRS)
#define LOST		3u					// the data frame that is lost in the first burst
#define ROUNDS		2u

static m17hd_self_mem_t *mem;
static m17hd_self_t res;
static uint32_t sum[4], cnt[4];

static const uint8_t me[6] = { 0, 0, 0, 0, 0x12, 0x34 }, peer[6] = { 0, 0, 0, 0, 0x56, 0x78 };
// An HD DATA text object: envelope, then Hebrew and English in UTF-8
static const uint8_t text[] = { 0xD1, 1, 0, 0, 0, 7, 0, 0, 0, 0,
	0xD7, 0xA9, 0xD7, 0x9C, 0xD7, 0x95, 0xD7, 0x9D, ' ', 'H', 'D', ' ', 'D', 'A', 'T', 'A', ' ', 's', 'e', 'l', 'f', '-',
	't', 'e', 's', 't', ':', ' ', 'o', 'n', 'e', ' ', 'f', 'r', 'a', 'm', 'e', ' ', 'i', 's', ' ', 'l', 'o', 's', 't', ' ',
	'a', 'n', 'd', ' ', 's', 'e', 'n', 't', ' ', 'a', 'g', 'a', 'i', 'n', '.', ' ', '1', '2', '3', '4', '5', '6', '7', '8',
	'9', '0' };

static void took(unsigned what, uint32_t us, uint32_t *max)
{
	sum[what] += us;
	cnt[what]++;
	if (us > *max)
		*max = us;
}

static uint32_t since(uint32_t t) { return hal_micros() - t; }

// ---- the receiving ends ----
static void v_start(const m17hd_id_t *id, bool late, void *ctx)
{
	m17hd_self_mem_t *m = ctx;

	m->u.air.named = !late && memcmp(id->src, peer, 6) == 0 && memcmp(id->dst, me, 6) == 0;
}

static void v_voice(const uint8_t (*imbe)[M17HD_IMBE_BYTES], void *ctx)
{
	m17hd_self_mem_t *m = ctx;
	unsigned at = m->u.air.voices;

	m->u.air.voices = (uint8_t)(at + 2u);
	if (imbe == NULL || at + 2u > M17HD_SELF_FRAMES || memcmp(imbe, m->bits[at], 2u * M17HD_IMBE_BYTES) != 0)
		m->u.air.wrong++;
}

static void v_end(m17hd_end_t why, void *ctx) { ((m17hd_self_mem_t *)ctx)->u.air.ended = why == M17HD_END_LAST; }
static const m17hd_hooks_t voice_hooks = { v_start, v_voice, v_end };

static bool d_accept(void *ctx, const uint8_t *obj, unsigned n)
{
	m17hd_self_mem_t *m = ctx;

	m->u.air.taken = n == sizeof text && memcmp(obj, text, n) == 0;
	return true;
}

static unsigned d_header(const uint8_t *b, int8_t L[M17HD_PAY_BITS], void *ctx)
{
	m17hd_self_mem_t *m = ctx;
	hdm_hdr_t h;

	(void)L;
	if (b == NULL || !hdm_header_read(b, &h) || !hdm_rx_burst(&m->u.air.to, &h, 1))
		return 0;
	return h.meta[10];
}

static void d_frame(int8_t *L, void *ctx)
{
	m17hd_self_mem_t *m = ctx;

	if (L == NULL)
		return;
	m17hd_data_limit(L);
	hdm_rx_frame(&m->u.air.to, L, &m->u.air.s);
}

static void d_end(bool eot, void *ctx)
{
	m17hd_self_mem_t *m = ctx;

	(void)eot;
	m->u.air.answered = hdm_rx_end(&m->u.air.to, 1, &m->u.air.answer);
}
static const m17hd_data_hooks_t data_hooks = { d_header, d_frame, d_end };

// ---- the steps ----
static void enc_step(m17hd_self_mem_t *m, unsigned i)
{
	const imbe_enc_mem_t e = { .s = &m->u.codec.c.st.q, .est = &m->u.codec.est, .p = &m->u.codec.c.pr, .buf = m->u.codec.c.buf };

	_Static_assert(sizeof m->w == sizeof(wave_t), "the synthetic signal's state");
	if (i == 0) {
		imbe_enc_init(&e);
		((wave_t *)(void *)m->w)->rnd = 1;
	}
	wave((wave_t *)(void *)m->w, m->pcm);
	uint32_t t = hal_micros();

	imbe_enc_frame(&e, m->pcm, m->bits[i]);
	took(0, since(t), &res.enc_us);
	if (i + 1u == M17HD_SELF_FRAMES) {
		res.bits_crc = ~crc32(0xFFFFFFFFu, m->bits[0], sizeof m->bits);
		res.pass |= res.bits_crc == M17HD_SELF_BITS_CRC ? M17HD_SELF_ENC : 0;
	}
}

static void dec_step(m17hd_self_mem_t *m, unsigned i)
{
	imbe_mem_t d;

	m17hd_imbe_map(&d, &m->u.codec.c);
	if (i == 0) {
		imbe_dec_init(&d);
		m->crc = 0xFFFFFFFFu;
	}
	uint32_t t = hal_micros();

	imbe_dec_frame(&d, m->bits[i], IMBE_ERRS(0, 0, 0), m->pcm);
	took(1, since(t), &res.dec_us);
	for (unsigned k = 0; k < AUDIO_BLOCK_SAMPLES; k++) {
		uint8_t b[2] = { (uint8_t)m->pcm[k], (uint8_t)((uint16_t)m->pcm[k] >> 8) };

		m->crc = crc32(m->crc, b, 2);
	}
	if (i + 1u == M17HD_SELF_FRAMES) {
		res.pcm_crc = ~m->crc;
		res.pass |= res.pcm_crc == M17HD_SELF_PCM_CRC ? M17HD_SELF_DEC : 0;
	}
}

static void voice_header(uint8_t b[30], uint8_t rec[15])
{
	memset(b, 0, 30);
	memcpy(b, me, 6);
	memcpy(b + 6, peer, 6);
	b[12] = M17HD_VERSION << 4 | M17HD_KIND_VOICE;
	b[13] = M17HD_CODEC_IMBE << 4;
	b[15] = 1;			// session
	uint16_t c = m17hd_crc16(b, 224);

	b[28] = (uint8_t)(c >> 8);
	b[29] = (uint8_t)c;
	memcpy(rec, b, 12);
	rec[12] = M17HD_VERSION << 4 | M17HD_CODEC_IMBE;
	c = m17hd_crc16(rec, 104);
	rec[13] = (uint8_t)(c >> 8);
	rec[14] = (uint8_t)c;
}

static void voice_step(m17hd_self_mem_t *m, unsigned i)
{
	uint8_t head[30], rec[15];
	int8_t *soft = (int8_t *)m->pcm;
	uint16_t sync = M17HD_SYNC_VOICE;

	_Static_assert(sizeof m->pcm >= M17HD_FRAME_SYMS, "one frame's soft values");
	if (i == 0) {
		memset(&m->u, 0, sizeof m->u);
		m17hd_rx_init(&m->u.air.rx, &voice_hooks, m);
		m17hd_rx_set_data(&m->u.air.rx, &data_hooks, m);
	}
	voice_header(head, rec);
	if (i < 2) {
		m17hd_frame_header(head, soft);
		sync = M17HD_SYNC_HEADER;
	} else {
		unsigned f = i - 2u, pos = f % M17HD_RECORD_FRAMES, sig = M17HD_POS_LAST << 12 | PAIRS;

		if (f + 1u < PAIRS) {
			sig = pos << 12;
			for (unsigned k = 0; k < 12; k++)
				sig |= (unsigned)m17hd_bit(rec, 12u * pos + k) << (11u - k);
		}
		m17hd_frame_voice(&m->bits[2u * f], (uint16_t)sig, soft);
	}
	uint32_t t = hal_micros();

	(void)m17hd_rx_unit(&m->u.air.rx, sync, soft, t);
	took(2, since(t), &res.voice_us);
	if (i + 1u == 2u + PAIRS && m->u.air.named && m->u.air.ended && m->u.air.voices == M17HD_SELF_FRAMES && m->u.air.wrong == 0)
		res.pass |= M17HD_SELF_VOICE;
}

// False: the exchange is over
static bool data_step(m17hd_self_mem_t *m)
{
	uint8_t coded[M17HD_PAY_BITS / 8];
	int8_t *soft = (int8_t *)m->pcm;
	unsigned k = m->u.air.k++;
	uint16_t sync = M17HD_SYNC_DATA;

	if (k == 0) {
		unsigned n;

		if (m->u.air.round == 0) {
			hdm_rx_init(&m->u.air.to, me, 0);
			m->u.air.s.work = &m->u.air.work;
			m->u.air.to.accept = d_accept;
			m->u.air.to.ctx = m;
			if (!hdm_tx_start(&m->u.air.from, peer, me, text, sizeof text, 0x4D37, 1))
				return false;
		}
		if (m->u.air.round == ROUNDS || !hdm_tx_next(&m->u.air.from, 1, &m->u.air.h, &n))
			return false;
		m->u.air.round++;
		m->u.air.n = (uint8_t)n;
	}
	if (k < 2) {
		hdm_header_build(&m->u.air.h, coded);
		sync = M17HD_SYNC_HEADER;
	} else if (k < 2u + m->u.air.n) {
		hdm_tx_frame(&m->u.air.from, k - 2u, coded);
	} else {
		for (unsigned i = 0; i < sizeof coded; i += 2) {
			coded[i] = M17HD_SYNC_EOT >> 8;
			coded[i + 1] = M17HD_SYNC_EOT & 0xFFu;
		}
		sync = M17HD_SYNC_EOT;
	}
	m17hd_frame_coded(sync, coded, soft);
	if (m->u.air.round == 1 && k == 2u + LOST)
		for (unsigned i = 0; i < M17HD_FRAME_SYMS; i += 3)
			soft[i] = (int8_t)-soft[i];		// a third of its symbols: its CRC cannot hold
	uint32_t t = hal_micros();

	(void)m17hd_rx_unit(&m->u.air.rx, sync, soft, t);
	if (sync == M17HD_SYNC_DATA)
		took(3, since(t), &res.data_us);
	if (sync != M17HD_SYNC_EOT)
		return true;
	m->u.air.k = 0;
	if (m->u.air.answered)
		hdm_tx_answer(&m->u.air.from, &m->u.air.answer);
	m->u.air.answered = false;
	if (m->u.air.from.state == HDM_DELIVERED && m->u.air.taken && m->u.air.round == 2 && m->u.air.to.delivered == 1) {
		res.pass |= M17HD_SELF_DATA;
		return false;
	}
	return true;
}

void m17hd_self_start(m17hd_self_mem_t *m)
{
	memset(&res, 0, sizeof res);
	memset(sum, 0, sizeof sum);
	memset(cnt, 0, sizeof cnt);
	res.running = true;
	mem = m;
}

bool m17hd_self_step(void)
{
	m17hd_self_mem_t *m = mem;

	if (m == NULL)
		return false;
	unsigned i = m->step++;
	bool more = true;

	if (i < AT_DEC)
		enc_step(m, i);
	else if (i < AT_VOICE)
		dec_step(m, i - AT_DEC);
	else if (i < AT_DATA)
		voice_step(m, i - AT_VOICE);
	else
		more = data_step(m);
	uint32_t s = stack_free();

	res.stack_free = s;
	res.percent = (uint8_t)(i < AT_DATA ? i * 90u / AT_DATA : 90u);
	if (more)
		return true;
	uint32_t *mean[4] = { &res.enc_mean_us, &res.dec_mean_us, &res.voice_mean_us, &res.data_mean_us };

	for (unsigned k = 0; k < 4; k++)
		*mean[k] = cnt[k] != 0 ? sum[k] / cnt[k] : 0;
	res.percent = 100;
	mem = NULL;
	res.running = false;
	res.done = true;
	return false;
}

void m17hd_self_stop(void)
{
	mem = NULL;
	res.running = false;
}

const m17hd_self_t *m17hd_self(void) { return &res; }
#endif
