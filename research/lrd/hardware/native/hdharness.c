// SPDX-License-Identifier: MIT
// M17 and HD as the firmware receives them on one channel, unmodified (m17hd_air.c, m17hd_rx.c, m17hd_code.c), for false-call counts.
// Voice only: HD DATA is off in this build. Only the audio side is replaced, by counters
#include <string.h>
#include "air/air_framer.h"
#include "air/air_softmodem.h"
#include "m17/m17_rx.h"
#include "m17hd/m17hd_air.h"
#include "m17hd/m17hd_frame.h"
#include "m17hd/m17hd_voice.h"

static air_softmodem_t sm;
static air_framer_t fr;
static m17_rx_t rx;
static m17hd_session_t s;
static uint8_t hard[M17HD_FRAME_SYMS / 4];
static int8_t soft[M17HD_FRAME_SYMS];
static int32_t hd_calls, m17_calls;

uint32_t hal_micros(void) { return 0; }
static void start(const m17hd_id_t *id, bool late, void *c) { (void)id; (void)late; (void)c; hd_calls++; }
static void voice(const uint8_t (*v)[M17HD_IMBE_BYTES], void *c) { (void)v; (void)c; }
static void end(m17hd_end_t why, void *c) { (void)why; (void)c; }
static const m17hd_hooks_t hooks = { .start = start, .voice = voice, .end = end };
const m17hd_hooks_t *m17hd_voice_hooks(void) { return &hooks; }
void m17hd_voice_begin(m17hd_entry_t *q) { (void)q; }
void m17hd_voice_end(void) { }
static void m17_start(const struct m17_rx *r, void *c) { (void)r; (void)c; m17_calls++; }
static void to_framer(const air_chunk_t *c, void *ctx) { (void)ctx; air_framer_rx(&fr, c); }

// out: HD calls heard, M17 calls, voice frames refused at the opening, silent openings (a frame accepted, no name yet),
// headers tried and failed, 32 ms halves during which the receiver was held by an unnamed HD "call"
void h_hd(const int16_t *x, int n, int32_t out[6])
{
	static const m17_engine_hooks_t mh = { .rx_start = m17_start };
	bool was = false;

	hd_calls = m17_calls = 0;
	memset(out, 0, 6 * sizeof out[0]);
	memset(&s, 0, sizeof s);
	m17_rx_init(&rx, &mh, NULL);
	m17hd_air_begin(&s, soft);
	air_framer_init(&fr, &m17hd_air_mode, &rx, hard, soft, M17HD_FRAME_SYMS);
	air_softmodem_rx_open(&sm, &m17hd_air_mode.profile, 8000, 0, 0, to_framer, NULL);
	for (int i = 0; i + 256 <= n; i += 256) {
		air_softmodem_rx(&sm, x + i, 256, (uint32_t)i * 125u);
		bool held = s.rx.open && !s.rx.in_call;
		out[3] += held && !was;
		out[5] += held;
		was = held;
	}
	out[0] = hd_calls;
	out[1] = m17_calls;
	out[2] = (int32_t)s.rx.stats.refused;
	out[4] = (int32_t)s.rx.stats.header_fail;
	m17hd_air_end();
}

// A true header, as levels: the control
void h_hd_header(int8_t line[M17HD_FRAME_SYMS])
{
	uint8_t b[30], rec[15];

	m17hd_voice_header(b, rec, (const uint8_t[6]){ 1, 2, 3, 4, 5, 6 }, (const uint8_t[6]){ 6, 5, 4, 3, 2, 1 }, 7);
	m17hd_frame_header(b, line);
}
