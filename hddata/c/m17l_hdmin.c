/* SPDX-License-Identifier: MIT */
#include "m17l_hdmin.h"
#include <string.h>

#if HDM_MAX_OBJECT > 1584u
#error "HDM_MAX_OBJECT must fit into one block at the lowest rate"
#endif

static const uint8_t WHITE[46] = {
	0xff, 0x83, 0xdf, 0x17, 0x32, 0x09, 0x4e, 0xd1, 0xe7, 0xcd, 0x8a, 0x91, 0xc6, 0xd5, 0xc4, 0xc4, 0x40, 0x21, 0x18, 0x4e, 0x55, 0x86, 0xf4,
	0xdc, 0x8a, 0x15, 0xa7, 0xec, 0x92, 0xdf, 0x93, 0x53, 0x30, 0x18, 0xca, 0x34, 0xbf, 0xa2, 0xc7, 0x59, 0x67, 0x8f, 0xba, 0x0d, 0x6d, 0xd8 };

static uint32_t be(const uint8_t *p, unsigned n)
{
	uint32_t v = 0;
	while (n--)
		v = v << 8 | *p++;
	return v;
}

static void put(uint8_t *p, unsigned n, uint32_t v)
{
	while (n--) {
		p[n] = (uint8_t)v;
		v >>= 8;
	}
}

static unsigned bit(const uint8_t *p, unsigned i) { return p[i >> 3] >> (7u - (i & 7u)) & 1u; }

static uint16_t crc16(const uint8_t *p, unsigned bits)
{
	uint16_t r = 0xFFFF;
	for (unsigned i = 0; i < bits; i++) {
		unsigned top = (r >> 15) ^ bit(p, i);
		r = (uint16_t)(r << 1);
		if (top)
			r ^= 0x5935;
	}
	return r;
}

uint32_t hdm_crc32(const uint8_t *p, unsigned n)
{
	uint32_t c = 0xFFFFFFFFu;
	while (n--) {
		c ^= *p++;
		for (int k = 0; k < 8; k++)
			c = (c >> 1) ^ (0xEDB88320u & (uint32_t)-(int32_t)(c & 1u));
	}
	return ~c;
}

static unsigned parity(unsigned x)
{
	x ^= x >> 4;
	x ^= x >> 2;
	return (x ^ x >> 1) & 1u;
}

/* walks through the coded bits; at() gives the place on air of coded bit i, or -1 if it is punctured */
typedef struct { unsigned i, acc, k, coded; } walk_t;

static int at(walk_t *w)
{
	w->acc += 368u;
	w->i++;
	if (w->acc < w->coded)
		return -1;
	w->acc -= w->coded;
	unsigned k = w->k++;
	return (int)((45u * k + 92u * k * k) % 368u);
}

void hdm_encode(const uint8_t *info, unsigned bits, uint8_t out[46])
{
	walk_t w = { 0, 0, 0, 2u * (bits + 6u) };
	unsigned reg = 0;
	memcpy(out, WHITE, 46);
	for (unsigned t = 0; t < bits + 6u; t++) {
		reg = (reg >> 1) | (t < bits ? bit(info, t) << 6 : 0);
		for (int j = 0; j < 2; j++) {
			int p = at(&w);
			if (p >= 0 && parity(reg & (j ? 0133u : 0171u)))
				out[p >> 3] ^= (uint8_t)(0x80u >> (p & 7));
		}
	}
}

#ifndef HDM_EXTERN_DECODE
void hdm_decode(const int8_t *soft, unsigned bits, hdm_scratch_t *s)
{
	unsigned n = bits + 6u;
	walk_t w = { 0, 0, 0, 2u * n };
	int16_t *m = s->m[0], *q = s->m[1];
	for (int i = 0; i < 64; i++)
		m[i] = -20000;
	m[0] = 0;
	for (unsigned t = 0; t < n; t++) {
		int L[2] = { 0, 0 };
		for (int j = 0; j < 2; j++) {
			int p = at(&w);
			if (p >= 0)
				L[j] = bit(WHITE, (unsigned)p) ? -soft[p] : soft[p];
		}
		memset(s->dec[t], 0, 8);
		for (unsigned a = 0; a < 64; a++) {                     /* new state a; its oldest bit was 0 or 1 */
			unsigned o0 = (a << 1) & 63u, r0 = (a >> 5) << 6 | o0;
			int b0 = parity(r0 & 0171u) ? -L[0] : L[0];
			b0 += parity(r0 & 0133u) ? -L[1] : L[1];
			int c0 = m[o0] + b0, c1 = m[o0 | 1u] - b0;      /* both generators contain the oldest bit: all signs turn */
			if (c1 > c0) {
				s->dec[t][a >> 3] |= (uint8_t)(1u << (a & 7u));
				c0 = c1;
			}
			q[a] = (int16_t)c0;
		}
		int16_t *x = m;
		m = q;
		q = x;
	}
	unsigned a = 0;
	memset(s->info, 0, sizeof s->info);
	for (unsigned t = n; t-- > 0;) {
		if (t < bits && a >> 5)
			s->info[t >> 3] |= (uint8_t)(0x80u >> (t & 7u));
		a = ((a << 1) & 63u) | (s->dec[t][a >> 3] >> (a & 7u) & 1u);
	}
}

#endif

/* ---- headers ---- */
void hdm_header_build(const hdm_hdr_t *h, uint8_t out[46])
{
	uint8_t b[30];
	memcpy(b, h->dst, 6);
	memcpy(b + 6, h->src, 6);
	b[12] = (uint8_t)(1u << 4 | h->kind);
	b[13] = (uint8_t)(h->codec << 4 | h->flags);
	put(b + 14, 2, h->session);
	memcpy(b + 16, h->meta, 12);
	put(b + 28, 2, crc16(b, 224));
	hdm_encode(b, 240, out);
}

bool hdm_header_read(const uint8_t b[30], hdm_hdr_t *h)
{
	if (crc16(b, 224) != be(b + 28, 2) || b[12] >> 4 != 1)
		return false;
	memcpy(h->dst, b, 6);
	memcpy(h->src, b + 6, 6);
	h->kind = b[12] & 15u;
	h->codec = b[13] >> 4;
	h->flags = b[13] & 15u;
	h->session = (uint16_t)be(b + 14, 2);
	memcpy(h->meta, b + 16, 12);
	return true;
}

#ifndef HDM_EXTERN_DECODE
static bool header_try(const int8_t *x, hdm_hdr_t *h, hdm_scratch_t *s)
{
	hdm_decode(x, 240, s);
	return hdm_header_read(s->info, h);
}

bool hdm_header_parse(int8_t *a, const int8_t *b, hdm_hdr_t *h, hdm_scratch_t *s)
{
	if (header_try(a, h, s))
		return true;
	if (!b)
		return false;
	if (header_try(b, h, s))
		return true;
	for (unsigned i = 0; i < HDM_SOFT; i++)
		a[i] = (int8_t)(a[i] + b[i]);
	return header_try(a, h, s);
}

#endif

static unsigned payload(uint8_t mcs) { return mcs == 1 ? 18u : mcs == 2 ? 26u : mcs == 3 ? 34u : 0; }
static unsigned info_bits(uint8_t mcs) { return 32u + 8u * payload(mcs) + (mcs == 1 ? 2u : 0); }
static bool has(const uint8_t *bm, unsigned i) { return bit(bm, i); }
static void set(uint8_t *bm, unsigned i) { bm[i >> 3] |= (uint8_t)(0x80u >> (i & 7u)); }

static unsigned count(const uint8_t *bm, unsigned n)
{
	unsigned c = 0;
	while (n--)
		c += has(bm, n);
	return c;
}

/* ---- receiving ---- */
void hdm_rx_init(hdm_rx_t *rx, const uint8_t me[6], uint32_t now_s)
{
	memset(rx, 0, sizeof *rx);
	memcpy(rx->me, me, 6);
	rx->memory_from = now_s;
}

static uint32_t hdr_crc(const hdm_hdr_t *h) { return be(h->meta + (h->kind == HDM_K_DATA ? 6 : 8), 4); }

static bool same(const hdm_rx_t *rx)
{
	return rx->active && !memcmp(rx->src, rx->h.src, 6) && rx->session == rx->h.session && rx->crc == hdr_crc(&rx->h);
}

static int finished(const hdm_rx_t *rx)
{
	for (unsigned i = 0; i < rx->done_n; i++)
		if (!memcmp(rx->done[i].src, rx->h.src, 6) && rx->done[i].session == rx->h.session && rx->done[i].crc == hdr_crc(&rx->h))
			return (int)i;
	return -1;
}

bool hdm_rx_burst(hdm_rx_t *rx, const hdm_hdr_t *h, uint32_t now_s)
{
	rx->busy = 0;
	if (memcmp(h->dst, rx->me, 6) || !memcmp(h->src, rx->me, 6) || (h->kind != HDM_K_DATA && h->kind != HDM_K_CONTROL))
		return false;
	rx->h = *h;
	if (rx->active && now_s - rx->t > HDM_PARTIAL_TTL_S)
		rx->active = 0;
	if (h->kind == HDM_K_CONTROL) {
		rx->busy = h->codec == HDM_QUERY || h->codec == HDM_CANCEL;
		return rx->busy;
	}
	uint32_t size = be(h->meta + 2, 4);
	unsigned k = payload(h->codec);
	uint32_t total = k ? size / k + (size % k != 0) : 0;
	if (!size || !total || h->meta[0] * 88u >= total || h->meta[1] != (total - h->meta[0] * 88u < 88u ? total - h->meta[0] * 88u : 88u))
		return false;                                           /* the header contradicts itself */
	rx->busy = 1;
	if (size > HDM_MAX_OBJECT || finished(rx) >= 0 || (rx->active && !same(rx)))
		return true;                                            /* answered in _end, nothing is stored */
	if (!rx->active) {
		rx->active = 1;
		rx->mcs = h->codec;
		rx->frames = (uint8_t)total;
		rx->size = (uint16_t)size;
		rx->session = h->session;
		rx->crc = hdr_crc(h);
		memcpy(rx->src, h->src, 6);
		memset(rx->bm, 0, sizeof rx->bm);
	}
	return true;
}

void hdm_rx_frame(hdm_rx_t *rx, const int8_t *soft, hdm_scratch_t *s)
{
	if (!rx->busy || rx->h.kind != HDM_K_DATA || !same(rx) || rx->mcs != rx->h.codec)
		return;
	unsigned n = info_bits(rx->mcs), k = payload(rx->mcs), c = 0;
	hdm_decode(soft, n, s);
	for (unsigned i = n - 16u; i < n; i++)
		c = c << 1 | bit(s->info, i);
	if ((crc16(s->info, n - 16u) ^ rx->session) != c || s->info[0] != 0 || s->info[1] >= rx->frames || has(rx->bm, s->info[1]))
		return;
	memcpy(rx->buf + s->info[1] * k, s->info + 2, k);
	set(rx->bm, s->info[1]);
}

static bool answer(hdm_rx_t *rx, hdm_hdr_t *a, uint8_t flags, uint32_t v)
{
	memset(a, 0, sizeof *a);
	memcpy(a->dst, rx->h.src, 6);
	memcpy(a->src, rx->me, 6);
	a->kind = HDM_K_ACK;
	a->codec = rx->h.kind == HDM_K_DATA ? rx->h.codec : 1;
	a->flags = flags;
	a->session = rx->h.session;
	a->meta[0] = rx->h.meta[0];
	if (flags == 0)
		memcpy(a->meta + 1, rx->bm, 11);
	else
		put(a->meta + 1, 4, flags == HDM_REFUSED ? v << 24 : v);
	rx->refused += flags == HDM_REFUSED;
	return true;
}

bool hdm_rx_end(hdm_rx_t *rx, uint32_t now_s, hdm_hdr_t *a)
{
	if (!rx->busy)
		return false;
	rx->busy = 0;
	const hdm_hdr_t *h = &rx->h;
	bool data = h->kind == HDM_K_DATA;
	if (!data && h->codec == HDM_CANCEL) {
		if (same(rx))
			rx->active = 0;
		return false;
	}
	if (finished(rx) >= 0) {
		rx->repeats += data;
		return answer(rx, a, HDM_COMPLETE, hdr_crc(h));
	}
	if (!same(rx)) {
		if (!data)
			return answer(rx, a, HDM_NOT_SEEN, now_s - rx->memory_from);
		return answer(rx, a, HDM_REFUSED, be(h->meta + 2, 4) > HDM_MAX_OBJECT ? HDM_R_TOO_LARGE : HDM_R_BUSY);
	}
	rx->t = now_s;
	if (count(rx->bm, rx->frames) < rx->frames)
		return answer(rx, a, 0, 0);
	rx->active = 0;
	if (hdm_crc32(rx->buf, rx->size) != rx->crc) {
		rx->damaged++;
		return answer(rx, a, HDM_REFUSED, HDM_R_DAMAGED);
	}
	if (!hdm_object_ok(rx->buf, rx->size) || !rx->accept || !rx->accept(rx->ctx, rx->buf, rx->size))
		return answer(rx, a, HDM_REFUSED, HDM_R_NOT_ACCEPTED);
	rx->delivered++;
	if (rx->done_n == HDM_REMEMBER)
		rx->memory_from = rx->done[rx->done_at].t;              /* what was finished until then may be forgotten */
	else
		rx->done_n++;
	memcpy(rx->done[rx->done_at].src, rx->src, 6);
	rx->done[rx->done_at].session = rx->session;
	rx->done[rx->done_at].crc = rx->crc;
	rx->done[rx->done_at].t = now_s;
	rx->done_at = (uint8_t)((rx->done_at + 1u) % HDM_REMEMBER);
	return answer(rx, a, HDM_COMPLETE, rx->crc);
}

/* ---- sending ---- */
static void all_missing(hdm_tx_t *tx)
{
	memset(tx->missing, 0, sizeof tx->missing);
	for (unsigned i = 0; i < tx->frames; i++)
		set(tx->missing, i);
}

bool hdm_tx_start(hdm_tx_t *tx, const uint8_t me[6], const uint8_t dst[6], const uint8_t *obj, unsigned n, uint16_t session, uint8_t mcs)
{
	unsigned k = payload(mcs);
	if (!k || n > HDM_MAX_OBJECT || !hdm_object_ok(obj, n))
		return false;
	memset(tx, 0, sizeof *tx);
	memcpy(tx->me, me, 6);
	memcpy(tx->dst, dst, 6);
	memcpy(tx->data, obj, n);
	tx->size = (uint16_t)n;
	tx->mcs = mcs;
	tx->session = session;
	tx->crc = hdm_crc32(obj, n);
	tx->frames = (uint8_t)((n + k - 1u) / k);
	tx->state = HDM_SENDING;
	all_missing(tx);
	return true;
}

bool hdm_tx_next(hdm_tx_t *tx, uint32_t now_s, hdm_hdr_t *h, unsigned *n)
{
	*n = 0;
	if (tx->state != HDM_SENDING && tx->state != HDM_WAITING)
		return false;
	memset(h, 0, sizeof *h);
	memcpy(h->dst, tx->dst, 6);
	memcpy(h->src, tx->me, 6);
	h->session = tx->session;
	if (tx->state == HDM_SENDING) {
		if (tx->idle >= HDM_MAX_IDLE || tx->bursts >= HDM_MAX_BURSTS) {
			tx->state = HDM_INTERRUPTED;
			return false;
		}
		tx->idle++;
		if (!tx->bursts++)
			tx->first = now_s;
		tx->sent_all = 1;                                       /* one block: the first burst holds everything */
		*n = count(tx->missing, tx->frames);
		h->kind = HDM_K_DATA;
		h->codec = tx->mcs;
		h->flags = HDM_ACK_REQ;
		h->meta[1] = tx->frames;
		put(h->meta + 2, 4, tx->size);
		put(h->meta + 6, 4, tx->crc);
		h->meta[10] = (uint8_t)*n;
	} else {
		if (tx->queries >= HDM_QUERIES) {
			tx->state = HDM_UNKNOWN;
			return false;
		}
		tx->queries++;
		h->kind = HDM_K_CONTROL;
		h->codec = HDM_QUERY;
		put(h->meta + 8, 4, tx->crc);
	}
	tx->state = HDM_WAITING;
	tx->asked = now_s;
	return true;
}

void hdm_tx_frame(const hdm_tx_t *tx, unsigned k, uint8_t out[46])
{
	uint8_t b[41] = { 0 };
	unsigned i = 0, size = payload(tx->mcs), n = info_bits(tx->mcs);
	for (;; i++)
		if (has(tx->missing, i) && k-- == 0)
			break;
	b[1] = (uint8_t)i;
	unsigned from = i * size, len = tx->size - from < size ? tx->size - from : size;
	memcpy(b + 2, tx->data + from, len);
	uint16_t c = crc16(b, n - 16u) ^ tx->session;
	for (unsigned j = 0; j < 16; j++)
		if (c >> (15u - j) & 1u)
			set(b, n - 16u + j);
	hdm_encode(b, n, out);
}

void hdm_tx_answer(hdm_tx_t *tx, const hdm_hdr_t *h)
{
	if (tx->state != HDM_WAITING || h->kind != HDM_K_ACK || memcmp(h->src, tx->dst, 6) || memcmp(h->dst, tx->me, 6) || h->session != tx->session)
		return;
	uint32_t v = be(h->meta + 1, 4);
	if (h->flags & HDM_COMPLETE) {
		if (v == tx->crc)
			tx->state = HDM_DELIVERED;
		return;
	}
	if (h->flags & HDM_REFUSED) {
		tx->state = HDM_REJECTED;
		tx->reason = h->meta[1];
		return;
	}
	if (h->flags & HDM_NOT_SEEN) {
		if (v < tx->asked - tx->first + 2u) {                   /* whole seconds on both sides: one more than the PC's margin */
			tx->state = HDM_UNKNOWN;
			return;
		}
		all_missing(tx);
	} else {
		uint8_t old = (uint8_t)count(tx->missing, tx->frames);
		if (h->meta[0] != 0)
			return;
		memset(tx->missing, 0, sizeof tx->missing);
		for (unsigned i = 0; i < tx->frames; i++)
			if (!has(h->meta + 1, i))
				set(tx->missing, i);
		unsigned left = count(tx->missing, tx->frames);
		if (left < old)
			tx->idle = 0;
		if (!left) {
			tx->state = HDM_UNKNOWN;                        /* everything is there, but not one word that the object is good */
			return;
		}
	}
	tx->queries = 0;
	tx->state = HDM_SENDING;
}

/* ---- objects ---- */
static bool utf8_ok(const uint8_t *p, unsigned n)
{
	while (n) {
		unsigned c = *p, k = c < 0x80 ? 0 : c >= 0xC2 && c < 0xE0 ? 1 : c >= 0xE0 && c < 0xF0 ? 2 : c >= 0xF0 && c < 0xF5 ? 3 : 9;
		if (!c || k >= n)
			return false;
		if ((c == 0xE0 && p[1] < 0xA0) || (c == 0xED && p[1] > 0x9F) || (c == 0xF0 && p[1] < 0x90) || (c == 0xF4 && p[1] > 0x8F))
			return false;                                   /* overlong, surrogates, above U+10FFFF */
		for (unsigned i = 1; i <= k; i++)
			if ((p[i] & 0xC0) != 0x80)
				return false;
		p += k + 1;
		n -= k + 1;
	}
	return true;
}

bool hdm_object_ok(const uint8_t *o, unsigned n)
{
	if (n < 11 || o[0] != 0xD1)
		return false;
	return o[1] == 1 ? utf8_ok(o + 10, n - 10) : o[1] == 2 ? n == 10 + 11 || n == 10 + 12 || n == 10 + 16 : o[1] == 3 && n == 10 + 12;
}
