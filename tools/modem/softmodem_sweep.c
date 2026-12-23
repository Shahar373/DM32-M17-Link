// SPDX-License-Identifier: MIT
/* Standard M17 through the DM32's receive code, with noise and idle time (docs/field-preview-2.1/SOFT_MODEM_OFFSET.md).
 * HOST, SYNTHETIC, no radio. Built and run by tools/modem/sweep.py.
 *
 *   m17_engine.c (the firmware's encoder) -> 4FSK, complex baseband at 48 kHz -> noise, tuning error, idle -> channel filter ->
 *   discriminator -> the 8 kHz copy the DM32 reads -> air_softmodem.c -> air_framer.c -> m17_air.c / m17_rx.c -> payload compared
 *
 * One modem runs through a whole stream of transmissions, as in a radio that stays on a channel.
 *
 *   softmodem_sweep KIND CN0 CFO IDLE_MS IDLE_KIND TRANSMISSIONS SEED [-v] [-a] [-t]
 *     KIND voice | fade (voice, 300 ms of it gone) | packet | none      CN0 dB-Hz      CFO Hz      IDLE_MS mean, 0.5 to 1.5 times that before each transmission
 *     IDLE_KIND noise | carrier (unmodulated, 200 to 1200 Hz off) | fm (an analog FM voice signal, slightly off)
 *     -a: the tuning error changes its sign after every transmission      -t: a line for each transmission first (tools/modem/offset_study.py):
 *       [frames right, frames wrong (bit = frame number), modem locked, its offset, its average (both in Hz) before it starts;
 *       the sync that found it: ms after the start, id, offset, average;
 *       the first time after that the lock ended in the call for want of syncs: ms, how often]
 *     -w FILE: keep the 8 kHz samples      -r FILE: take them from there instead of computing them (the other arguments as they were)
 * One JSON line. A transmission is "lost" when nothing of it arrived. "wild" is the modem's offset beyond what its own search accepts. */
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "air/air_softmodem.h"
#include "air/air_syms.h"
#include "m17/m17_engine.h"
#include "m17/m17_rx.h"

#define FS 48000
#define OSR 10
#define DEV 800.0f			/* Hz per symbol level */
#define VOICE_FRAMES 25u
#define PACKET_BYTES 60u
#define OFF_LIMIT (16 * 3 / 2 * 256)	/* air_softmodem.c OFF_MAX */

/* ---- random numbers: the same on every computer ---- */
static uint64_t rs;
static uint32_t rnd(void)
{
	uint64_t z = (rs += 0x9E3779B97F4A7C15ull);

	z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
	z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
	return (uint32_t)((z ^ (z >> 31)) >> 16);
}
static float uni(void) { return ((float)(rnd() >> 8) + 0.5f) / 16777216.0f; }
static float keep;
static bool have;
static float gauss(void)
{
	float u, v, s;

	if (have) {
		have = false;
		return keep;
	}
	do {
		u = 2 * uni() - 1;
		v = 2 * uni() - 1;
		s = u * u + v * v;
	} while (s >= 1 || s == 0);
	s = sqrtf(-2 * logf(s) / s);
	keep = v * s;
	have = true;
	return u * s;
}

/* ---- the receiver under test ---- */
static struct {
	m17_rx_t rx;
	air_framer_t fr;
	air_softmodem_t modem;
	uint8_t hard[M17_FRAME_SYMS / 4];
	int8_t soft[M17_FRAME_SYMS];
	uint32_t t_us;
	uint64_t samples, wild;		/* 8 kHz samples, and those the modem's offset was out of its limits */
	unsigned wild_runs;
	bool was_wild;
} r;

static uint8_t sent[VOICE_FRAMES + 1][16], pkt[PACKET_BYTES];
static unsigned got_right, got_wrong, pkt_right, pkt_wrong, false_events;
static uint32_t mask_right, mask_wrong;	/* of this transmission's voice frames; a wrong frame number is bit 31 */
static bool on_air;			/* a transmission or its tail is in the chain */
static unsigned air_ms, found_ms, found_id;	/* its first sync at or after the link setup's */
static double found_off, found_avg;
static unsigned end_ms, ends;		/* the lock ran out: no sync was accepted for 90 ms */

static void on_voice(const uint8_t *v, uint16_t fn, int errs, bool lich, void *ctx)
{
	(void)lich;
	(void)ctx;
	if (errs < 0 || v == NULL)
		return;
	fn &= 0x7FFF;
	if (!on_air)
		false_events++;
	else if (fn == VOICE_FRAMES)
		return;			/* the closing frame carries no voice */
	else if (fn < VOICE_FRAMES && !memcmp(v, sent[fn], 16)) {
		got_right++;
		mask_right |= 1u << fn;
	} else {
		got_wrong++;
		mask_wrong |= 1u << (fn < VOICE_FRAMES ? fn : 31);
	}
}
static void on_packet(const uint8_t *d, uint16_t n, void *ctx)
{
	(void)ctx;
	if (!on_air)
		false_events++;
	else if (n == PACKET_BYTES + 1 && !memcmp(d + 1, pkt, PACKET_BYTES))
		pkt_right++;
	else
		pkt_wrong++;
}
static void chunk(const air_chunk_t *c, void *ctx) { air_framer_rx(ctx, c); }

static double off_hz(void) { return r.modem.off / 4096.0 * DEV; }
static double avg_hz(void) { return r.modem.dc / 1024 / 5.8; }

static void modem_in(int16_t x)
{
	static int16_t buf[80];
	static unsigned n;

	buf[n++] = x;
	if (n < 80)
		return;
	n = 0;

	uint16_t since = r.modem.since_sync;
	bool locked = r.modem.locked;

	air_softmodem_rx(&r.modem, buf, 80, r.t_us);	/* 10 ms, as the tap's buffer halves */
	air_ms += on_air ? 10 : 0;
	if (on_air && !found_ms && air_ms >= 40 && r.modem.since_sync < since) {
		found_ms = air_ms;
		found_id = r.modem.sync_wait_id;
		found_off = off_hz();
		found_avg = avg_hz();
	} else if (on_air && found_ms && locked && !r.modem.locked && r.modem.since_sync > 2 * M17_FRAME_SYMS) {
		end_ms = ends++ ? end_ms : air_ms;
	}
	r.t_us += 10000;
	bool wild = r.modem.off > OFF_LIMIT || r.modem.off < -OFF_LIMIT;

	r.samples += 80;
	r.wild += wild ? 80 : 0;
	r.wild_runs += wild && !r.was_wild;
	r.was_wild = wild;
}

/* ---- the channel ---- */
#define CH_N 57				/* +-5 kHz at -6 dB: ASSUMED, the FD6818's 12.5 kHz filter is not published */
#define TAP_N 241			/* the 8 kHz copy's low pass: near flat to 2.7 kHz, -6 dB at 3.1 kHz, as measured on an HR_C7000 */
static float ch[CH_N], tap[TAP_N];
static void lowpass(float *h, int n, float fc)
{
	float sum = 0;

	for (int i = 0; i < n; i++) {
		float x = (float)(i - n / 2), w = 0.54f - 0.46f * cosf(2 * (float)M_PI * (float)i / (float)(n - 1));

		h[i] = w * (x == 0 ? 2 * fc / FS : sinf(2 * (float)M_PI * fc / FS * x) / ((float)M_PI * x));
		sum += h[i];
	}
	for (int i = 0; i < n; i++)
		h[i] /= sum;
}

/* The samples kept for the next receiver, and with them the random numbers' state behind each stretch */
static FILE *tap_out, *tap_in;
static void stretch(void)
{
	if (tap_out && fwrite(&rs, sizeof rs, 1, tap_out) + fwrite(&keep, sizeof keep, 1, tap_out) + fwrite(&have, sizeof have, 1, tap_out) != 3)
		exit(4);
	if (tap_in && fread(&rs, sizeof rs, 1, tap_in) + fread(&keep, sizeof keep, 1, tap_in) + fread(&have, sizeof have, 1, tap_in) != 3)
		exit(4);
}

static float sigma, phase_hz;
/* One 48 kHz sample: amplitude (0: no signal) and frequency in */
static void sample(float amp, float hz)
{
	static float zi[2 * CH_N], zq[2 * CH_N], f[2 * TAP_N], li, lq;
	static unsigned at, fat, dec;
	static double ph;
	int16_t out;

	if (tap_in) {
		if (++dec < 6)
			return;
		dec = 0;
		if (fread(&out, sizeof out, 1, tap_in) != 1)
			exit(4);
		modem_in(out);
		return;
	}

	ph += 2 * M_PI * (double)(hz + phase_hz) / FS;
	if (ph > M_PI)
		ph -= 2 * M_PI;
	else if (ph < -M_PI)
		ph += 2 * M_PI;
	at = at ? at - 1 : CH_N - 1;
	zi[at] = zi[at + CH_N] = amp * cosf((float)ph) + sigma * gauss();
	zq[at] = zq[at + CH_N] = amp * sinf((float)ph) + sigma * gauss();

	float i = 0, q = 0;

	for (unsigned k = 0; k < CH_N; k++) {
		i += ch[k] * zi[at + k];
		q += ch[k] * zq[at + k];
	}
	fat = fat ? fat - 1 : TAP_N - 1;
	f[fat] = f[fat + TAP_N] = atan2f(q * li - i * lq, i * li + q * lq) * (FS / (2 * (float)M_PI));
	li = i;
	lq = q;
	if (++dec < 6)
		return;
	dec = 0;

	float y = 0;

	for (unsigned k = 0; k < TAP_N; k++)
		y += tap[k] * f[fat + k];
	y *= 5.8f;			/* counts per Hz */
	out = (int16_t)(y > 32767 ? 32767 : y < -32768 ? -32768 : y);
	if (tap_out && fwrite(&out, sizeof out, 1, tap_out) != 1)
		exit(4);
	modem_in(out);
}

/* ---- the transmission ---- */
static m17_engine_t tx;
static unsigned tx_at;
static bool tx_voice(uint8_t c2[2][8], void *ctx)
{
	(void)ctx;
	memcpy(c2, sent[tx_at++], 16);
	if (tx_at == VOICE_FRAMES)
		m17_engine_tx_stop(&tx);
	return true;
}
static unsigned encode(bool packet, uint8_t *syms, unsigned max)
{
	static const m17_engine_hooks_t hooks = { .tx_voice = tx_voice };
	m17_engine_cfg_t cfg = { .own = 1 + rnd(), .dst = M17_ADDR_BROADCAST, .tx_kind = packet ? M17_TX_PACKET : M17_TX_VOICE };
	uint8_t b[48];
	unsigned n = 0, k;

	for (unsigned i = 0; i < sizeof sent; i++)
		((uint8_t *)sent)[i] = (uint8_t)rnd();
	for (unsigned i = 0; i < PACKET_BYTES; i++)
		pkt[i] = (uint8_t)(32 + rnd() % 95);
	tx_at = 0;
	m17_engine_init(&tx, &cfg, &hooks, NULL);
	if (!m17_engine_tx_start(&tx, 5, packet ? pkt : NULL, packet ? PACKET_BYTES : 0))
		exit(2);
	while ((k = m17_engine_tx_read(&tx, b, sizeof b)) != 0)
		for (unsigned i = 0; i < 4 * k && n < max; i++)
			syms[n++] = air_sym_get(b, (uint16_t)i);
	return n;
}

#define RRC_HALF 4
static float rrc[2 * RRC_HALF * OSR + 1];
static void shape(void)
{
	float sum = 0, a = 0.5f, p = (float)M_PI;

	for (int i = 0; i <= 2 * RRC_HALF * OSR; i++) {
		float t = (float)(i - RRC_HALF * OSR) / OSR, d = p * t * (1 - 16 * a * a * t * t);

		rrc[i] = t == 0 ? 1 - a + 4 * a / p : fabsf(d) < 1e-4f ? a / sqrtf(2) * ((1 + 2 / p) * sinf(p / (4 * a)) + (1 - 2 / p) * cosf(p / (4 * a)))
			: (sinf(p * t * (1 - a)) + 4 * a * t * cosf(p * t * (1 + a))) / d;
		sum += rrc[i];
	}
	for (int i = 0; i <= 2 * RRC_HALF * OSR; i++)
		rrc[i] *= OSR / sum;
}
static void transmit(const uint8_t *syms, unsigned n, bool fade)
{
	for (int s = 0; s < (int)((n + 2 * RRC_HALF) * OSR); s++) {
		float hz = 0;
		int c = s / OSR - 2 * RRC_HALF;

		for (int k = c; k <= c + 2 * RRC_HALF + 1; k++) {
			int j = s - k * OSR;

			if (k >= 0 && k < (int)n && j >= 0 && j <= 2 * RRC_HALF * OSR)
				hz += rrc[j] * (float)air_sym_level(syms[k]);
		}
		sample(fade && s >= 192 * OSR * 10 && s < 192 * OSR * 10 + FS * 3 / 10 ? 0 : 1, hz * DEV);
	}
}

static void idle(const char *kind, unsigned n)
{
	float hz = (uni() < 0.5f ? -1 : 1) * (200 + 1000 * uni()), a = 0, b = 0, f1 = 200 + 600 * uni();

	for (unsigned i = 0; i < n; i++) {
		if (*kind == 'n') {
			sample(0, 0);
		} else if (*kind == 'c') {
			sample(1, hz);
		} else {		/* two tones and a syllable rate, 2 kHz peak: speech-like only in level and pauses */
			a += f1 / FS;
			b += 2.7f * f1 / FS;
			a -= floorf(a);
			b -= floorf(b);
			float s = sinf(2 * (float)M_PI * 4 * (float)i / FS);

			sample(1, hz / 4 + 1000 * (s > 0 ? s : 0) * (sinf(2 * (float)M_PI * a) + sinf(2 * (float)M_PI * b)));
		}
	}
}

int main(int argc, char **argv)
{
	static const m17_engine_hooks_t hooks = { .rx_voice_fec = on_voice, .rx_packet = on_packet };
	static uint8_t syms[192 * 64];

	if (argc < 8)
		return 2;
	const char *kind = argv[1];
	unsigned mean = (unsigned)atoi(argv[4]) * (FS / 1000), n = (unsigned)atoi(argv[6]), lost = 0, lost_wild = 0;
	bool verbose = false, alternate = false, trace = false, none = *kind == 'n', packet = *kind == 'p';

	for (int i = 8; i < argc; i++) {
		verbose |= !strcmp(argv[i], "-v");
		alternate |= !strcmp(argv[i], "-a");
		trace |= !strcmp(argv[i], "-t");
		if (!strcmp(argv[i], "-w") && i + 1 < argc)
			tap_out = fopen(argv[++i], "wb");
		else if (!strcmp(argv[i], "-r") && i + 1 < argc)
			tap_in = fopen(argv[++i], "rb");
	}
	rs = strtoull(argv[7], NULL, 0) * 0x1000003u;
	sigma = sqrtf(FS / powf(10, (float)atof(argv[2]) / 10) / 2);
	phase_hz = (float)atof(argv[3]);
	lowpass(ch, CH_N, 5000);
	lowpass(tap, TAP_N, 3100);
	shape();
	r.t_us = 1000000;
	m17_rx_init(&r.rx, &hooks, NULL);
	air_framer_init(&r.fr, &m17_air_mode, &r.rx, r.hard, r.soft, M17_FRAME_SYMS);
	if (!air_softmodem_rx_open(&r.modem, &m17_air_mode.profile, 8000, 0, 0, chunk, &r.fr))
		return 3;
	for (unsigned i = 0; i < n; i++) {
		idle(argv[5], mean / 2 + (unsigned)((float)mean * uni()));
		stretch();
		if (none)
			continue;
		unsigned k = encode(packet, syms, sizeof syms), before = got_right + pkt_right;
		bool wild = r.was_wild, locked = r.modem.locked;
		double off = off_hz(), avg = avg_hz();

		if (alternate && i)
			phase_hz = -phase_hz;
		mask_right = mask_wrong = 0;
		air_ms = found_ms = found_id = end_ms = ends = 0;
		found_off = found_avg = 0;

		on_air = true;
		transmit(syms, k, *kind == 'f');
		for (unsigned t = 0; t < FS / 20; t++)
			sample(0, 0);
		stretch();
		on_air = false;
		if (trace)
			printf("[%u,%u,%d,%.0f,%.0f,%u,%u,%.0f,%.0f,%u,%u]\n", (unsigned)(packet ? got_right + pkt_right - before : mask_right),
			       (unsigned)mask_wrong, locked, off, avg, found_ms, found_id, found_off, found_avg, end_ms, ends);
		if (got_right + pkt_right == before) {
			lost++;
			lost_wild += wild || r.was_wild;
			if (verbose)
				fprintf(stderr, "lost %u wild %d->%d off %d\n", i, wild, r.was_wild, r.modem.off);
		}
	}
	printf("{\"kind\":\"%s\",\"cn0\":%s,\"cfo\":%s,\"idle_ms\":%s,\"idle\":\"%s\",\"seed\":%s,\"sent\":%u,\"lost\":%u,\"lost_wild\":%u,"
	       "\"frames_sent\":%u,\"right\":%u,\"wrong\":%u,\"false\":%u,\"seconds\":%.1f,\"wild_seconds\":%.2f,\"wild_runs\":%u,\"locks\":%u,"
	       "\"rejects\":%u}\n", kind, argv[2], argv[3], argv[4], argv[5], argv[7], none ? 0 : n, lost, lost_wild,
	       none ? 0 : packet ? n : n * VOICE_FRAMES, got_right + pkt_right, got_wrong + pkt_wrong, false_events, (double)r.samples / 8000,
	       (double)r.wild / 8000, r.wild_runs, (unsigned)r.fr.stats.locks, (unsigned)r.fr.stats.rejects);
	return 0;
}
