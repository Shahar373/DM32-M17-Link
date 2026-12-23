// SPDX-License-Identifier: MIT
// HOST ONLY: a flat interface to the HD receiver for ctypes (hdlab/native.py): events are recorded, never played
#include <stdlib.h>
#include <string.h>

#include "hd_tx.h"

enum { EV_START = 1, EV_LATE = 2, EV_VOICE = 3, EV_LOST = 4, EV_END = 5 };
typedef struct {
	int32_t kind, arg;
	uint8_t data[24];
} hd_event_t;

typedef struct {
	m17hd_rx_t rx;
	hd_event_t *ev;
	unsigned n, max;
} hd_host_t;

static void add(hd_host_t *h, int kind, int arg, const void *data, unsigned len)
{
	if (h->n == h->max)
		h->ev = realloc(h->ev, (h->max = h->max ? 2 * h->max : 256) * sizeof *h->ev);
	hd_event_t *e = &h->ev[h->n++];

	memset(e, 0, sizeof *e);
	e->kind = kind;
	e->arg = arg;
	if (data)
		memcpy(e->data, data, len);
}

static void start(const m17hd_id_t *id, bool late, void *ctx) { add(ctx, late ? EV_LATE : EV_START, id->codec, id, 12); }
static void voice(const uint8_t (*imbe)[M17HD_IMBE_BYTES], void *ctx) { add(ctx, imbe ? EV_VOICE : EV_LOST, 0, imbe, 22); }
static void end(m17hd_end_t why, void *ctx) { add(ctx, EV_END, why, NULL, 0); }
static const m17hd_hooks_t hooks = { start, voice, end };

hd_host_t *hd_host_open(void)
{
	hd_host_t *h = calloc(1, sizeof *h);

	m17hd_rx_init(&h->rx, &hooks, h);
	return h;
}

void hd_host_close(hd_host_t *h)
{
	free(h->ev);
	free(h);
}

int hd_host_unit(hd_host_t *h, unsigned sync, const int8_t *soft, uint32_t t) { return m17hd_rx_unit(&h->rx, (uint16_t)sync, soft, t); }
void hd_host_lost(hd_host_t *h) { m17hd_rx_lost(&h->rx); }
void hd_host_reset(hd_host_t *h) { m17hd_rx_reset(&h->rx); }
unsigned hd_host_events(hd_host_t *h, hd_event_t *out, unsigned max)
{
	unsigned n = h->n < max ? h->n : max;

	if (n)
		memcpy(out, h->ev, n * sizeof *out);
	if (max)
		h->n = 0;
	return max ? n : h->n;
}

const m17hd_rx_stats_t *hd_host_stats(const hd_host_t *h) { return &h->rx.stats; }
unsigned hd_host_sizes(int which) { return which == 0 ? sizeof(m17hd_rx_t) : which == 1 ? sizeof(m17hd_work_t) : sizeof(m17hd_rx_stats_t); }
int hd_host_header_decode(const int8_t *L, uint8_t *b)
{
	m17hd_work_t w;

	return m17hd_viterbi(&w, L, M17HD_INFO_MAX, M17HD_PAY_BITS, b);
}
int hd_host_voice_decode(const int8_t *L, uint16_t *sig, uint8_t *imbe)
{
	m17hd_work_t w;

	return m17hd_voice_decode(&w, L, sig, (uint8_t (*)[M17HD_IMBE_BYTES])imbe);
}
