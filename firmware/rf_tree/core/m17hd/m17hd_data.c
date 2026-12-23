// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3 laboratory: HD DATA received by the radio (m17hd_data.h)
#include "config.h"
#if CONFIG_M17LINK_HD_DATA	// the whole file
#include "m17hd_data.h"

#include <string.h>

#include "hal_time.h"
#ifdef M17HD_HOST_PIPE
#define LOCK()		((void)0)
#define UNLOCK()	((void)0)
#else
#include "FreeRTOS.h"
#include "task.h"
#define LOCK()		taskENTER_CRITICAL()
#define UNLOCK()	taskEXIT_CRITICAL()
#endif

// The receiver of the host tests, with the radio's own decoder in the place of its own (same code, same puncturing)
#include "hdmin/m17l_hdmin.c"

#define LOAD(x)		__atomic_load_n(&(x), __ATOMIC_ACQUIRE)
#define STORE(x, v)	__atomic_store_n(&(x), (v), __ATOMIC_RELEASE)

enum { RAW_FRAME = 0x91, RAW_END = 0x92 };

static m17hd_data_t *raw_from;		// where the host link task takes frames from; NULL: the memory is not ours
static bool raw_on;
static m17hd_mail_t mail[M17HD_MAIL];
static uint8_t mail_head, mail_tail;	// the receiver's task moves head, the UI task tail
static m17hd_data_stats_t stats;

static uint32_t now_s(void) { return hal_millis() / 1000u; }

// `soft` is the radio's de-whitened, limited values; s->work its workspace
void hdm_decode(const int8_t *soft, unsigned bits, hdm_scratch_t *s)
{
	memset(s->info, 0, sizeof s->info);
	(void)m17hd_data_viterbi(s->work, soft, bits + M17HD_TAIL, s->info);
}

// Limited to four bits, 7 at half the frame's mean magnitude: measured better than unlimited values for data
// (docs/hd-data/COMPARISON.md), and what the raw interface carries. L is changed in place
void m17hd_data_limit(int8_t *L)
{
	int32_t sum = 0;

	for (unsigned i = 0; i < M17HD_PAY_BITS; i++)
		sum += L[i] < 0 ? -L[i] : L[i];
	if (sum == 0)
		return;
	// 7 / (sum / 368 / 2) = 5152 / sum; 16 fractional bits. Not above 7: a frame of next to nothing
	int32_t k = sum > 736 ? (int32_t)((5152u << 16) / (uint32_t)sum) : 7 << 16;

	for (unsigned i = 0; i < M17HD_PAY_BITS; i++) {
		int32_t v = (L[i] < 0 ? -L[i] : L[i]) * k;	// at most 126 x 7 x 2^16

		v = (v + 32768) >> 16;
		if (v > 7)
			v = 7;
		L[i] = (int8_t)(L[i] < 0 ? -v : v);
	}
}

// ---- towards the computer ----
static m17hd_raw_slot_t *raw_slot(m17hd_data_t *d)
{
	if (!LOAD(raw_on))
		return NULL;
	if ((uint8_t)(d->head - LOAD(d->tail)) >= M17HD_RAW_SLOTS) {
		stats.raw_dropped++;
		return NULL;
	}
	return &d->ring[d->head % M17HD_RAW_SLOTS];
}

static void put16(uint8_t *b, unsigned v) { b[0] = (uint8_t)(v >> 8); b[1] = (uint8_t)v; }
static void put32(uint8_t *b, uint32_t v) { put16(b, v >> 16); put16(b + 2, v & 0xFFFFu); }

static void raw_end(m17hd_data_t *d)
{
	if (!d->raw_open)
		return;
	d->raw_open = false;
	m17hd_raw_slot_t *s = raw_slot(d);

	if (s == NULL)
		return;			// the computer sees the end in the next reception's number
	s->b[0] = RAW_END;
	put16(s->b + 1, d->raw_id);
	s->b[3] = d->raw_seq;
	put32(s->b + 4, hal_millis());
	s->len = 8;
	STORE(d->head, (uint8_t)(d->head + 1));
}

// kind: 1 header, 2 data. L: limited and de-whitened; on the wire the values are as on air
static void raw_frame(m17hd_data_t *d, uint8_t kind, const int8_t *L)
{
	uint32_t ms = hal_millis();

	// A header long after the frame before it: another transmission (the last one had no readable header or no end)
	if (kind == 1 && d->raw_open && d->raw_seq != 0 && ms - d->raw_ms > 60u)
		raw_end(d);
	if (!d->raw_open) {
		d->raw_open = true;
		d->raw_id++;
		d->raw_seq = 0;
	}
	d->raw_ms = ms;
	uint8_t seq = d->raw_seq++;

	if (L == NULL)
		return;			// nothing usable: a gap in the sequence
	m17hd_raw_slot_t *s = raw_slot(d);

	if (s == NULL)
		return;
	s->b[0] = RAW_FRAME;
	put16(s->b + 1, d->raw_id);
	s->b[3] = seq;
	s->b[4] = kind;
	put32(s->b + 5, ms);
	s->b[9] = 0;			// quality: not defined for this radio
	for (unsigned i = 0; i < M17HD_PAY_BITS; i += 2) {
		int a = m17hd_bit(m17hd_white, i) ? -L[i] : L[i];
		int b = m17hd_bit(m17hd_white, i + 1) ? -L[i + 1] : L[i + 1];

		s->b[10 + i / 2] = (uint8_t)((a & 15) << 4 | (b & 15));
	}
	s->len = M17HD_RAW_BODY;
	STORE(d->head, (uint8_t)(d->head + 1));
}

void m17hd_data_raw(bool on) { STORE(raw_on, on); }

unsigned m17hd_data_raw_take(uint8_t *out, unsigned max)
{
	unsigned n = 0;

	// The memory can go back at any time (the radio's task is the more urgent one): the copy is made with it held off
	LOCK();
	m17hd_data_t *d = raw_from;

	if (d != NULL && d->tail != LOAD(d->head)) {
		const m17hd_raw_slot_t *s = &d->ring[d->tail % M17HD_RAW_SLOTS];

		if (s->len <= max) {
			n = s->len;
			memcpy(out, s->b, n);
		}
		STORE(d->tail, (uint8_t)(d->tail + 1));
	}
	UNLOCK();
	return n;
}

#if CONFIG_M17LINK_HD_TX
bool m17hd_data_burst_put(unsigned i, const uint8_t *u)
{
	LOCK();
	m17hd_data_t *d = raw_from;

	if (d != NULL) {
		d->burst.headers[i / 8] = (uint8_t)((d->burst.headers[i / 8] & ~(0x80u >> (i & 7u))) | (u[0] == 1 ? 0x80u >> (i & 7u) : 0));
		memcpy(d->burst.frames[i], u + 1, sizeof d->burst.frames[i]);
	}
	UNLOCK();
	return d != NULL;
}

bool m17hd_data_burst_get(unsigned i, uint8_t *u)
{
	LOCK();
	const m17hd_data_t *d = raw_from;

	if (d != NULL) {
		u[0] = m17hd_bit(d->burst.headers, i) ? 1 : 2;
		memcpy(u + 1, d->burst.frames[i], sizeof d->burst.frames[i]);
	}
	UNLOCK();
	return d != NULL;
}

bool m17hd_data_burst_count(uint8_t n)
{
	LOCK();
	m17hd_data_t *d = raw_from;

	if (d != NULL)
		d->burst.n = n;
	UNLOCK();
	return d != NULL;
}
#endif

// ---- the radio's own receiver ----
static bool accept(void *ctx, const uint8_t *obj, unsigned n)
{
	const m17hd_data_t *d = ctx;
	uint8_t h = mail_head;

	if ((uint8_t)(h - LOAD(mail_tail)) >= M17HD_MAIL) {
		stats.full++;
		return false;		// not confirmed, not remembered: the sender's repeat is taken again
	}
	m17hd_mail_t *m = &mail[h % M17HD_MAIL];

	memcpy(m->src, d->rx.src, sizeof m->src);
	m->n = (uint16_t)n;
	memcpy(m->obj, obj, n);
	STORE(mail_head, (uint8_t)(h + 1));
	return true;
}

bool m17hd_data_take(m17hd_mail_t *out)
{
	uint8_t t = mail_tail;

	if (t == LOAD(mail_head))
		return false;
	*out = mail[t % M17HD_MAIL];
	STORE(mail_tail, (uint8_t)(t + 1));
	return true;
}

#if CONFIG_M17LINK_HD_TX
// One header each way between the receiver's task and the UI task. A second one before the first was taken replaces it
typedef struct {
	bool full;
	hdm_hdr_t h;
} note_t;
static note_t owed, heard;

static void leave(note_t *n, const hdm_hdr_t *h)
{
	LOCK();
	n->h = *h;
	n->full = true;
	UNLOCK();
}

static bool pick(note_t *n, hdm_hdr_t *out)
{
	if (!LOAD(n->full))
		return false;
	LOCK();
	*out = n->h;
	n->full = false;
	UNLOCK();
	return true;
}

bool m17hd_data_answer(hdm_hdr_t *out) { return pick(&owed, out); }
bool m17hd_data_answered(hdm_hdr_t *out) { return pick(&heard, out); }
#endif

static void progress(const m17hd_data_t *d)
{
	stats.want = d->rx.active ? d->rx.frames : 0;
	stats.have = d->rx.active ? (uint8_t)count(d->rx.bm, d->rx.frames) : 0;
}

static unsigned on_header(const uint8_t *b, int8_t L[M17HD_PAY_BITS], void *ctx)
{
	m17hd_data_t *d = ctx;
	hdm_hdr_t h;

	if (LOAD(raw_on)) {
		m17hd_data_limit(L);
		raw_frame(d, 1, L);
	}
	if (b == NULL || !hdm_header_read(b, &h)) {
		stats.header_fail++;
		return 0;
	}
	d->read = true;			// the header comes twice: the burst is counted at its end
	d->data = d->known && hdm_rx_burst(&d->rx, &h, now_s());
#if CONFIG_M17LINK_HD_TX
	d->answered = d->known && h.kind == HDM_K_ACK && memcmp(h.dst, d->rx.me, 6) == 0;
	if (d->answered)
		d->heard = h;		// it counts when the burst is over: the header comes twice
#endif
	progress(d);
	return h.kind == HDM_K_DATA && h.meta[10] <= 88u ? h.meta[10] : 0;
}

static void on_frame(int8_t *L, void *ctx)
{
	m17hd_data_t *d = ctx;

	if (L != NULL)
		m17hd_data_limit(L);
	if (LOAD(raw_on))
		raw_frame(d, 2, L);
	if (!d->data || L == NULL)
		return;
	stats.frames++;
	hdm_rx_frame(&d->rx, L, &d->s);
	progress(d);
}

static void on_end(bool eot, void *ctx)
{
	m17hd_data_t *d = ctx;
	hdm_hdr_t answer;

	(void)eot;
	raw_end(d);
	stats.bursts += d->read;
	stats.others += d->read && !d->data;
	d->read = false;
#if CONFIG_M17LINK_HD_TX
	if (d->answered)
		leave(&heard, &d->heard);
	stats.others -= d->answered;
	d->answered = false;
#endif
	if (d->data) {
		if (hdm_rx_end(&d->rx, now_s(), &answer)) {
#if CONFIG_M17LINK_HD_TX
			leave(&owed, &answer);	// whether it is sent is the operator's setting (m17hd_link.c)
#else
			stats.withheld++;
#endif
		}
		stats.delivered = d->rx.delivered;
		stats.repeats = d->rx.repeats;
		stats.damaged = d->rx.damaged;
		stats.refused = d->rx.refused;
	}
	d->data = false;
	progress(d);
}

const m17hd_data_hooks_t m17hd_data_hooks = { on_header, on_frame, on_end };

void m17hd_data_open(m17hd_data_t *d)
{
	static const uint8_t nobody[6];

	hdm_rx_init(&d->rx, nobody, now_s());
	d->s.work = &d->work;
	d->rx.accept = accept;
	d->rx.ctx = d;
	// The counters go on over the times the mode is off
	d->rx.delivered = stats.delivered;
	d->rx.repeats = stats.repeats;
	d->rx.damaged = stats.damaged;
	d->rx.refused = stats.refused;
	d->raw_id = (uint16_t)hal_millis();	// a computer that stayed connected must not take a new reception for an old one
	LOCK();
	raw_from = d;
	UNLOCK();
}

void m17hd_data_close(void)
{
	LOCK();
	raw_from = NULL;
	UNLOCK();
	stats.have = stats.want = 0;
}

void m17hd_data_station(m17hd_data_t *d, uint64_t own)
{
	uint8_t me[6];

	d->known = own != 0;
	for (unsigned i = 0; i < 6; i++)
		me[i] = (uint8_t)(own >> (40u - 8u * i));
	if (memcmp(me, d->rx.me, 6) != 0) {
		memcpy(d->rx.me, me, 6);
		d->rx.active = 0;	// it was for the address before
	}
}

const m17hd_data_stats_t *m17hd_data_stats(void) { return &stats; }
#endif
