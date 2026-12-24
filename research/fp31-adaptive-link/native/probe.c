// SPDX-License-Identifier: MIT
// HOST ONLY, SIMULATION: RadioFoundry's soft modem and framer exactly as the FP3 image compiles them, with the FP3 sync table, and
// in the place of M17's and HD's receivers a hook that tries a list of frame formats. It answers what no ideal-timing model can:
// are the frames found, and is the format recognised? Discriminator samples in, one record per 40 ms unit out.
#include "config.h"

#include <string.h>

#include "air/air_framer.h"
#include "air/air_softmodem.h"
#include "m17hd_air.h"

uint32_t hal_micros(void) { return 0; }

#define MAXINFO	310
#define MAXPOS	1500
typedef struct {
	int32_t info, k, ngen, gen[4], two, coded, limit, crc, sync_id, npos;
	int32_t pos[MAXPOS];		// code word bit i sits at channel bit pos[i], or -1
	uint8_t white[368];
	int32_t period;			// ngen x info: above it the code word repeats
} fmt_t;
typedef struct {
	uint32_t t_us;
	int32_t sync_id, chosen, errs, open;	// chosen: format index or -1
	uint8_t bits[40];		// decoded information bits of the chosen (else the last tried) format
	int8_t soft[192];
	int32_t all_errs[8], all_ok[8];
} rec_t;

static struct {
	air_framer_t fr;
	air_softmodem_t modem;
	uint8_t hard[48];
	int8_t soft[192];
	air_mode_t mode;
	fmt_t f[8];
	int nf, open, sticky, cur, trust;
	int16_t lvl, off;
	rec_t *out;
	int n, max, locks_lost;
	uint32_t grid;		// not 0: a call may open only on this frame grid (a genie; interleaved formats, see phy.py)
} s;

static int viterbi(const fmt_t *f, const float *L, uint8_t *u)
{
	static float m[2][64];
	static uint8_t dec[MAXINFO][64];
	const int S = 1 << (f->k - 1);
	float full[MAXINFO * 4] = { 0 };

	for (int i = 0; i < f->npos; i++)
		if (f->pos[i] >= 0)
			full[i % f->period] += L[f->pos[i]];
	for (int i = 0; i < S; i++)
		m[0][i] = i ? -1e9f : 0;
	for (int t = 0; t < f->info; t++) {
		const float *a = m[t & 1], *y = full + t * f->ngen;
		float *b = m[~t & 1], bm[16];

		for (int o = 0; o < 1 << f->ngen; o++) {
			bm[o] = 0;
			for (int g = 0; g < f->ngen; g++)
				bm[o] += (o >> g) & 1 ? -y[g] : y[g];
		}
		for (int q = 0; q < S; q++) {
			int r = (q >> (f->k - 2)) << (f->k - 1) | ((q << 1) & (S - 1)), o0 = 0, o1 = 0;

			for (int g = 0; g < f->ngen; g++) {
				o0 |= __builtin_parity(r & f->gen[g]) << g;
				o1 |= __builtin_parity((r | 1) & f->gen[g]) << g;
			}
			float x = a[r & (S - 1)] + bm[o0], z = a[(r & (S - 1)) | 1] + bm[o1];

			dec[t][q] = z > x;
			b[q] = z > x ? z : x;
		}
	}
	for (int t = f->info - 1, q = 0; t >= 0; t--) {
		u[t] = (uint8_t)(q >> (f->k - 2));
		q = ((q << 1) & (S - 1)) | dec[t][q];
	}
	int errs = 0, reg = 0;
	uint8_t c[MAXINFO * 4];

	for (int t = 0; t < f->info; t++) {
		reg = reg >> 1 | u[t] << (f->k - 1);
		for (int g = 0; g < f->ngen; g++)
			c[t * f->ngen + g] = (uint8_t)__builtin_parity(reg & f->gen[g]);
	}
	for (int i = 0; i < f->npos; i++)
		if (f->pos[i] >= 0)
			errs += (L[f->pos[i]] < 0) != c[i % f->period];
	return errs;
}

static bool crc6_ok(const uint8_t *u, int n)	// n bits and their CRC-6
{
	unsigned r = 63;

	for (int i = 0; i < n + 6; i++) {
		unsigned top = (r >> 5 ^ u[i]) & 1u;

		r = (r << 1 & 63u) ^ (top ? 0x27u : 0u);
	}
	return r == 0;
}

static uint16_t word(int id)
{
	const air_sync_t *y = s.mode.profile.sync;

	for (int i = 0; i < s.mode.profile.nsyncs; i++)
		if (y[i].id == id && y[i].nsyms == 8)
			return (uint16_t)(y[i].syms[0] << 8 | y[i].syms[1]);
	return 0;
}

static uint16_t head(const air_frame_t *a, void *ctx)
{
	(void)ctx;
	int id = a->flags & AIR_FRAME_NO_SYNC ? -1 : a->sync_id;
	int8_t dummy[368];
	rec_t scratch, *r = s.n < s.max ? &s.out[s.n] : &scratch;

	if (id < 0 && !s.open)
		return 0;
	if (s.grid && !s.open) {
		uint32_t d = (a->t_us - s.grid) % 40000u;

		if (a->t_us + 500u < s.grid || (d > 500u && d < 39500u))
			return 0;
	}
	bool known = id < 0;
	for (int i = 0; i < s.nf; i++)
		known |= s.f[i].sync_id == id;
	if (!known)
		return 0;
	if (!s.open)
		s.lvl = 0;
	if (!m17hd_llr(s.soft, id < 0 ? 0 : word(id), &s.lvl, &s.off, dummy))
		return 0;
	memset(r, 0, sizeof *r);
	r->t_us = a->t_us;
	r->sync_id = id;
	r->chosen = -1;
	memcpy(r->soft, s.soft, 192);
	float best = 1e9f;

	for (int i = 0; i < s.nf; i++) {
		const fmt_t *f = &s.f[i];
		float L[368];
		uint8_t u[MAXINFO];

		r->all_errs[i] = -1;
		if (id >= 0 ? f->sync_id != id : f->sync_id != s.f[s.cur].sync_id)
			continue;
		for (int k = 0; k < 184; k++) {
			float y = (s.soft[8 + k] * 16.f - s.off) * 3.f / s.lvl, p = y < 0 ? -y : y;

			if (f->two) {
				L[k] = f->white[k] ? -y : y;
			} else {
				float q = p > 2 ? 2 * p - 2 : p;

				L[2 * k] = (y < 0 ? -q : q) * (f->white[2 * k] ? -1 : 1);
				L[2 * k + 1] = (2 - p) * (f->white[2 * k + 1] ? -1 : 1);
			}
		}
		int e = viterbi(f, L, u);
		bool ok = e <= f->limit && (!f->crc || crc6_ok(u, f->info - 12));

		r->all_errs[i] = e;
		r->all_ok[i] = ok;
		if (ok && (float)e / f->coded < best) {
			best = (float)e / f->coded;
			r->chosen = i;
			r->errs = e;
			memset(r->bits, 0, sizeof r->bits);
			for (int k = 0; k < f->info; k++)
				r->bits[k >> 3] |= (uint8_t)(u[k] << (7 - (k & 7)));
		}
	}
	if (r->chosen >= 0) {
		s.cur = r->chosen;
		s.trust = 0;
	} else {
		s.trust++;
	}
	if (!s.open && (r->chosen < 0 || id < 0))
		return 0;			// as HD: a lock outside a call needs the code to agree
	s.open = 1;
	r->open = 1;
	s.n += s.n < s.max;
	if (s.sticky && s.trust > s.sticky) {	// following on decodes: this many bad frames in a row end it
		s.open = 0;
		return 0;
	}
	return 192;
}
static void rx_frame(const air_frame_t *f, void *c) { (void)f; (void)c; }
static void rx_lost(void *c) { (void)c; s.locks_lost += s.open; s.open = 0; }
static bool stray(void *c, uint8_t id, uint8_t misses)
{
	(void)c; (void)id;
	return s.open ? misses > (s.sticky ? s.sticky : 2) : true;
}
static void chunk(const air_chunk_t *c, void *ctx) { air_framer_rx(ctx, c); }

int probe_sizes(void) { return (int)(sizeof(fmt_t) << 16 | sizeof(rec_t)); }

// lost: missed syncs that end a lock (FP3: 5). sticky 0: FP3's rule; else frames without a decode that end it
int probe_run(const fmt_t *f, int nf, int lost, int sticky, uint32_t grid, const int16_t *x, unsigned n, rec_t *out, int max, int *locks_lost)
{
	uint32_t t = 1000000;

	memset(&s, 0, sizeof s);
	memcpy(s.f, f, nf * sizeof *f);
	s.nf = nf;
	s.grid = grid;
	s.out = out;
	s.max = max;
	s.sticky = sticky;
	s.mode = m17hd_air_mode;
	s.mode.head = head;
	s.mode.rx_frame = rx_frame;
	s.mode.rx_lost = rx_lost;
	s.mode.rx_discontinuity = NULL;
	s.mode.stray = stray;
	s.mode.lost_frames = (uint8_t)lost;
	air_framer_init(&s.fr, &s.mode, &s, s.hard, s.soft, 192);
	if (!air_softmodem_rx_open(&s.modem, &s.mode.profile, 8000, 0, 0, chunk, &s.fr))
		return -1;
	for (unsigned at = 0; at + 80 <= n; at += 80, t += 10000)
		air_softmodem_rx(&s.modem, x + at, 80, t);
	*locks_lost = s.locks_lost;
	return s.n;
}
