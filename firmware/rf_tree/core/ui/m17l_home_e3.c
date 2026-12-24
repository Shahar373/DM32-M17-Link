// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Home design E.3 "Technical" (Phase 25A, CONFIG_M17LINK_HOME=6; docs/phase25a/HOME_E3_ARCHITECTURE.md and
// SCREEN_LAYOUT.md). The selected evolution of design E: the same data, laid out as a traditional transceiver face.
//
//   zone                                3/16    one line, small and dim; the UTC time only with a GPS fix
//   453.625 MHz                     +600k       the frequency, the largest thing on the screen, left-aligned
//   COUNTY RPT                                  the channel's name (VFO: its transmit side)
//   ---------------------------------------
//   [M17] CAN 3  V 3200  To ALL                 the mode and its own settings
//   Host linked  RX 12  TX 3                    a status line: host link, RX-only, host TX armed (empty otherwise)
//   ---------------------------------------
//   RSSI  Receiving                 -84 dBm     the receiver's reading now
//   |||||||||||||||                             20 segments, -120 to -60 dBm, the scale RadioFoundry's FM meter uses
//   -120    -100     -80     -60
//   ---------------------------------------
//   Last heard  4X1ABC              3m ago      the last station heard, and its average as this radio measured it
//                                               (Phase 25B: every source, and "Receiving" while a call is open)
//   ---------------------------------------
//   Messages  2 new                             the newest message either way, with its delivery state
//
// Display only. Nothing here changes the channel, the radio's settings, a transmission or the TX permission: it reads
// radio_view_t, ui_state_t and the read-only accessors of the M17 applications and the host link, as design E does.
// What the radio has not measured is left out or named as missing, never filled in: no S units, no BER, no SNR, no
// distance, no transmit power, and the signal now is never shown as a station's.
//
// RC2.1 (CONFIG_M17LINK_RC21, docs/rc2-1/README.md "Home screen"): on a channel the name comes first in the large font
// and the frequency under it (the VFO keeps the frequency first), the channel's position reads "CH 3/16" and a split
// channel names its TX frequency; the mode row adds the power level; the meter is "Live RSSI" with the time since
// the squelch opened; the last station's own levels ("Last", "Avg") and a short meter of its last level follow it;
// while transmitting the station called replaces the last station; a sent message's state has its color (green
// receipt, amber waiting, red failed, grey unknown) and its attempts on air. The strip, hint row and banners are the
// UI's (ui_screens.c, overlay 1691)
//
// It draws the quiet channel, FM and air-band reception, and the transmitting radio (FM, M17); M17 reception above
// RadioFoundry's own call lines (m17l_home_e3_rx). A DMR call, a refused PTT, the monitor, scan, hotspot, frequency
// entry, large text and a display under 240x240 keep RadioFoundry's screens.
#include "config.h"

#if CONFIG_M17LINK_HOME == 6
#include <string.h>
#include "m17link/m17link_hd_ui.h"
#include "ui_screens.h"
#include "ui_svc.h"
#include "gfx.h"
#include "fmt.h"
#include "i18n.h"
#include "hal_time.h"
#include "m17l_home.h"
#include "m17l_home_e3.h"
#include "m17l_e3_meter.h"
#include "m17l_e3_heard.h"
#if CONFIG_M17LINK_HEBREW
#include "m17h_text.h"
#endif
#if CONFIG_M17LINK_APPS
#include "../../m17link_apps/m17l_rf_apps.h"
#if CONFIG_M17LINK_RC21 && CONFIG_M17LINK_ROLE
#include "m17link/m17link_role_ui.h"	// RC2.1: the role panel (Gateway, PC / Terminal) on the home (overlay 1690)
#endif
#if CONFIG_M17LINK_RC23 && CONFIG_M17LINK_RC21
#include "m17link/m17link_rc23_ui.h"	// RC2.3: telemetry words on the status line (overlay 1696)
#endif
uint8_t ui_m17a_unread(void);				// core/m17link/m17link_ui.c
const char *ui_m17a_msg_status(const m17l_msg_t *m);	// the words of Sent ("delivered" only on a receipt)
#endif

#define E3_MIN_W	240	// the layout needs the 240 px class's fonts; smaller displays keep RadioFoundry's home
#define E3_MIN_H	240
#define BCAST_ADDR	0xFFFFFFFFFFFFull

// The meter's last lit count, for its hysteresis (m17l_e3_meter.h): one byte, the screen's only state
// RC2.1: the rows draw_e3 calls in sequence keep their own frames, so draw_e3's frame (on the deepest UI stack path,
// under the RX and TX blocks) holds only what it needs itself. Other profiles inline them as before
#if CONFIG_M17LINK_RC21
#define E3_ROW __attribute__((noinline))
#else
#define E3_ROW
#endif

static int8_t meter_prev = -1;

// What the screen says, gathered once a draw from read-only sources
typedef struct {
	bool rtl;			// the UI language is written right to left (its labels are)
	bool host, host_armed, rx_only;
	char codec[16];			// M17: the radio's own voice mode, short; else ""
#if CONFIG_M17LINK_KISS
	ui_m17link_t link;
	bool link_ok;
#endif
	int unread;			// -1: no M17 messages in this build
	char heard[12];			// the last station heard, "" none
	uint64_t heard_addr;
	uint32_t heard_age_ms;
	bool now;			// an M17 call is being received now: heard is its caller ("" not decoded yet)
	uint8_t rx_state;		// with now: radio_m17_rx_state_t of the call
#if CONFIG_M17LINK_APPS
	const m17l_msg_t *last;		// the newest received message
	uint32_t last_age_ms;
	const m17l_msg_t *mine;		// the newest sent to one station
	uint32_t mine_age_ms;
#endif
} e3_info_t;

// ------------------------------------------------------------------ text helpers

// The paragraph level of a text as the bidi layer would draw it: 1 when its first strong letter is Hebrew
static bool is_rtl(const char *s)
{
#if CONFIG_M17LINK_HEBREW
	char disp[48];
	m17h_mixed_to_display(s, disp, sizeof disp);
	return m17h_disp_level(disp) != 0;
#else
	(void)s;
	return false;
#endif
}

// A text in display order, fitted to max_w: Hebrew reordered by the bidi layer, Latin as it is. Returns its width
static int disp_fit(const font_t *f, const char *text, int max_w, char *out, size_t cap)
{
	char d[64];
#if CONFIG_M17LINK_HEBREW
	size_t lim = (size_t)(max_w / f->w) * 2u + 1u;	// two bytes a Hebrew letter: no more than fits is converted
	m17h_mixed_to_display(text, d, lim < sizeof d ? lim : sizeof d);
#elif CONFIG_M17LINK_APPS
	m17l_utf8_to_display(text, d, sizeof d);
#else
	str_copy(d, sizeof d, text);
#endif
	gfx_text_fit(f, d, max_w, out, cap);
	return gfx_text_width(f, out);
}

// A text at the start side of the line: the left in a left-to-right UI, the right in a right-to-left one. It may
// take max_w at most; returns the x just past it on the inside (where the next item starts)
static int at_start(const e3_info_t *h, const font_t *f, int y, const char *text, int max_w, color_t c)
{
	char out[64];
	int tw = disp_fit(f, text, max_w, out, sizeof out);
	if (h->rtl) {
		int x = gfx_width() - tw;
		gfx_text(f, x, y, out, c);
		return x;
	}
	gfx_text(f, 0, y, out, c);
	return tw;
}

// A value at the end side (the right in a left-to-right UI, the left in a right-to-left one), drawn left to right
// as it is: a frequency, a dBm value, a time, a callsign or a count keeps its order whatever the UI language.
// Returns its width
static int at_end(const e3_info_t *h, const font_t *f, int y, const char *value, color_t c)
{
	int vw = gfx_text_width(f, value);
	gfx_text(f, h->rtl ? 0 : gfx_width() - vw, y, value, c);
	return vw;
}

// A message's text, its own direction: a Hebrew text from the right, a Latin one from the left, whatever the UI's
static void text_line(const font_t *f, const char *text, int y, color_t c)
{
	char out[64];
	int tw = disp_fit(f, text, gfx_width(), out, sizeof out);
	gfx_text(f, is_rtl(text) ? gfx_width() - tw : 0, y, out, c);
}

static void sep(int y)
{
	gfx_hline(0, y, gfx_width(), ui_col.line);
}

// "-85 dBm", or "-- dBm" with no reading
static void dbm_text(sbuf_t *b, int dbm, bool valid)
{
	if (valid)
		sb_i32(b, dbm);
	else
		sb_str(b, "--");
	sb_str(b, " dBm");
}

// ------------------------------------------------------------------ data

static E3_ROW void gather(const radio_view_t *v, e3_info_t *h)
{
	memset(h, 0, sizeof *h);
	h->rtl = is_rtl(TR(M17H_HOME_LAST, "Last heard"));
	h->rx_only = M17LINK_RF_OFF;
	h->unread = -1;
#if CONFIG_M17
	// The call being received now (Phase 25B): its caller as the radio decoded it, never a station from before
	if (v->ch.mode == RADIO_MODE_M17 && v->state == RS_RX && (v->m17.flags & RADIO_M17_RX)) {
		h->now = true;
		h->rx_state = v->m17.rx_state;
		str_copy(h->heard, sizeof h->heard, v->m17.caller);
	}
#endif
#if CONFIG_M17LINK_KISS
	h->link_ok = ui_svc_m17link(&h->link);
	if (h->link_ok) {
		h->host = h->link.session;
		h->host_armed = h->link.armed;
#if CONFIG_M17LINK_C2_1600
		if (v->ch.mode == RADIO_MODE_M17)
			str_copy(h->codec, sizeof h->codec,
#if CONFIG_M17LINK_HD_TX
				m17hs_codec() == M17HS_CODEC_IMBE ? TR(M17HF_LIVE, "HD LIVE") :
#endif
				h->link.c1600_built && h->link.c1600_tx ?
				TR(M17H_HOME_VD1600_SHORT, "V+D 1600") : TR(M17H_HOME_V3200_SHORT, "V 3200"));
#endif
	}
#endif
#if CONFIG_M17LINK_APPS
	m17l_apps_t *a = m17l_rf_apps();
	if (a == NULL)
		return;
	uint32_t now = a->ops.now_ms(a->ops.ctx);
	h->unread = ui_m17a_unread();
	h->last = m17l_msgr_inbox_at(&a->msgr, 0);
	// Phase 25B (KI-25.1-1): the newest of every source the receiver feeds (m17l_e3_heard.h), the most specific first
	e3h_cand_t c[3];
	memset(c, 0, sizeof c);
	const m17l_lq_t *q = m17l_rf_lq();
	m17l_lq_station_t lq;
	if (q != NULL && m17l_lq_heard(q, 0, &lq) && (lq.last.flags & M17L_LQ_F_SRC)) {
		c[0].addr = lq.last.src;
		c[0].at_ms = lq.heard_ms;
		c[0].src = lq.last.frames != 0 ? E3H_STREAM : E3H_PACKET;
	}
	if (h->last != NULL) {
		c[1].addr = h->last->peer;
		c[1].at_ms = h->last->at_ms;
		c[1].src = E3H_TEXT;
	}
	for (unsigned i = 0; i < M17L_MSGR_STATIONS; i++) {
		const m17l_station_t *st = &a->msgr.stations[i];
		if (st->addr != 0 && (c[2].addr == 0 || (int32_t)(st->at_ms - c[2].at_ms) > 0)) {
			c[2].addr = st->addr;
			c[2].at_ms = st->at_ms;
			c[2].src = E3H_REPORT;
		}
	}
	int k = h->now ? -1 : e3h_newest(c, 3, now);
	if (k >= 0 && c[k].addr != BCAST_ADDR) {
		m17l_addr_text(c[k].addr, h->heard);
		h->heard_addr = c[k].addr;
		h->heard_age_ms = e3h_age(now, c[k].at_ms);
	}
	if (h->last != NULL)
		h->last_age_ms = now - h->last->at_ms;
	for (unsigned i = 0; h->mine == NULL && i < a->msgr.n_sent; i++) {
		const m17l_msg_t *m = m17l_msgr_sent_at(&a->msgr, i);
		if (m != NULL && m->peer != BCAST_ADDR)	// a message to everyone has no receipt
			h->mine = m;
	}
	if (h->mine != NULL)
		h->mine_age_ms = now - h->mine->at_ms;
#else
	(void)v;
#endif
}

// ------------------------------------------------------------------ channel and frequency

// Zone or VFO (start), the UTC time with a GPS fix, and the position in the zone or the VFO step (end)
static int draw_place_row(const radio_view_t *v, const e3_info_t *h, int y)
{
	const font_t *f = ui_layout.tiny;
	char right[32];
	sbuf_t b;
	sb_init(&b, right, sizeof right);
#if CONFIG_GPS
	// The clock is the GPS's: its last fix's UTC time while the GPS is on and the fix holds. No GPS, GPS off or no fix:
	// no time shown, never a guess
	ui_position_t p;
	if (ui_svc_gps_power() == UI_GPS_POWER_ON && ui_svc_position(&p) && p.fix && p.utc_hms != 0xFFFFFFFFu) {
		sb_u32(&b, p.utc_hms / 10000u, 2);
		sb_chr(&b, ':');
		sb_u32(&b, p.utc_hms / 100u % 100u, 2);
		sb_str(&b, " UTC  ");
	}
#endif
	if (v->vfo) {
		sb_str(&b, TR(HOME_LABEL_STEP, "Step "));
		uint32_t st = v->vfo_step_hz;
		sb_u32(&b, st / 1000u, 1);
		if (st % 1000u) {
			sb_chr(&b, '.');
			sb_u32(&b, (st % 1000u) / 100u, 1);
		}
		sb_chr(&b, 'k');
	} else if (v->zone_size) {
#if CONFIG_M17LINK_RC21
		sb_str(&b, "CH ");
#endif
		sb_u32(&b, v->zone_pos + 1u, 1);
		sb_chr(&b, '/');
		sb_u32(&b, v->zone_size, 1);
	}
	int rw = right[0] ? at_end(h, f, y, right, ui_col.dim) + f->w : 0;
	char left[24];
	sb_init(&b, left, sizeof left);
	if (v->vfo) {
		sb_str(&b, "VFO ");
		sb_chr(&b, (char)('A' + (v->vfo_index & 1u)));
	} else {
		sb_str(&b, v->zone_name[0] ? v->zone_name : "-");
	}
	at_start(h, f, y, left, gfx_width() - rw, v->vfo ? ui_col.warn : ui_col.dim);
	return y + f->h + 2;
}

// The frequency, large and left-aligned, as precise as the radio formats it (sb_freq); the transmit frequency while
// transmitting, marked TX. The offset to the transmit side at the end of the line
#if CONFIG_M17LINK_RC21
#define FREQ_F	ff	// RC2.1: the caller's font (large on the VFO, medium under a channel's name)
static int draw_freq_row(const radio_view_t *v, int y, const font_t *ff)
#else
#define FREQ_F	(L->large)
static int draw_freq_row(const radio_view_t *v, int y)
#endif
{
	const ui_layout_t *L = &ui_layout;
	char buf[24];
	sbuf_t b;
	bool tx = v->state == RS_TX;
	sb_init(&b, buf, sizeof buf);
	sb_freq(&b, tx ? v->ch.tx_hz : v->ch.rx_hz);
	int x = gfx_text(FREQ_F, 0, y, buf, ui_col.fg);
	int ty = y + FREQ_F->ascent - L->tiny->ascent;
	x = gfx_text(L->tiny, x + 3, ty, "MHz", ui_col.dim);
	if (tx)
		gfx_text(L->tiny, x + L->tiny->w, ty, "TX", ui_col.tx);
	else if (v->ch.tx_hz != v->ch.rx_hz && !v->ch.rx_only) {
		sb_init(&b, buf, sizeof buf);
#if CONFIG_M17LINK_RC21
		if (!v->vfo) {	// a channel names its transmit frequency (the VFO's name row already does)
			sb_str(&b, "TX ");
			sb_freq(&b, v->ch.tx_hz);
		} else
#endif
		sb_split(&b, v->ch.rx_hz, v->ch.tx_hz);
		int ow = gfx_text_width(L->tiny, buf);
		if (x + 2 * L->tiny->w + ow <= gfx_width())
#if CONFIG_M17LINK_RC21
			gfx_text(L->tiny, gfx_width() - ow, ty, buf, ui_col.dim);
#else
			gfx_text(L->tiny, gfx_width() - ow, y + 2, buf, ui_col.dim);
#endif
	}
	return y + FREQ_F->h + 1;
#undef FREQ_F
}

// The channel's name; with none stored "Channel N"; on the VFO its transmit side ("TX 147.660" or "Simplex")
static int draw_name_row(const radio_view_t *v, const e3_info_t *h, int y)
{
	const font_t *f = ui_layout.medium;
	char buf[40];
	sbuf_t b;
	sb_init(&b, buf, sizeof buf);
	color_t c = ui_col.fg;
	if (v->vfo) {
		f = ui_layout.small;
		c = ui_col.dim;
		if (v->ch.rx_only || v->am || v->bcast) {
			sb_str(&b, TR(WORD_RX_ONLY, "RX only"));
		} else if (v->ch.tx_hz != v->ch.rx_hz) {
			sb_str(&b, "TX ");
			sb_freq(&b, v->ch.tx_hz);
			sb_str(&b, " MHz");
		} else {
			sb_str(&b, TR(M17H_HOME_SHIFT, "Shift"));
			sb_chr(&b, ' ');
			sb_split(&b, v->ch.rx_hz, v->ch.tx_hz);	// "Off": simplex
		}
		y += (ui_layout.medium->h - f->h) / 2;
	} else if (v->ch.name[0]) {
		sb_str(&b, v->ch.name);
	} else {
		sb_str(&b, "CH ");
		sb_u32(&b, v->channel_number, 1);
		c = ui_col.dim;
	}
#if CONFIG_M17LINK_RC21
	// RC2.1: a channel's name is the largest text when it is Latin and fits whole; else the medium font (Hebrew has no
	// large glyphs). The row's height follows the font used
	if (!v->vfo && v->ch.name[0] && !is_rtl(buf) && gfx_text_width(ui_layout.large, buf) <= gfx_width()) {
		gfx_text(ui_layout.large, 0, y, buf, c);
		return y + ui_layout.large->h + 1;
	}
#endif
	// A channel's name keeps its own direction (a Hebrew name from the right) and is shortened in the middle
	char out[64];
	int tw = disp_fit(f, buf, gfx_width(), out, sizeof out);
	// the VFO's transmit side is a label of the UI: at the start side of a right-to-left UI (KI-25.1-2)
	gfx_text(f, (v->vfo ? h->rtl : is_rtl(buf)) ? gfx_width() - tw : 0, y, out, c);
	return (v->vfo ? y - (ui_layout.medium->h - f->h) / 2 : y) + ui_layout.medium->h + 2;
}

// ------------------------------------------------------------------ mode

// A mode tag: the word in a square box, no rounded corners
static int tag(int x, int y, const char *word, color_t fg, color_t bg)
{
	const font_t *f = ui_layout.small;
	int tw = gfx_text_width(f, word);
	gfx_fill(x, y, tw + 6, f->h + 2, bg);
	gfx_text(f, x + 3, y + 1, word, fg);
	return x + tw + 6;
}

// One item after the tag, two characters apart; an item that does not fit is left out whole, never cut
static int item(int x, int y, const char *s, color_t c)
{
	const font_t *f = ui_layout.small;
#if CONFIG_M17LINK_RC21
	int sx = x + 2 * f->w;	// RC2.1: two full characters between the parameters
#else
	int sx = x + f->w + f->w / 2;
#endif
	if (sx + gfx_text_width(f, s) > gfx_width())
		return x;
	return gfx_text(f, sx, y + 1, s, c);
}

static E3_ROW int draw_mode_row(const radio_view_t *v, const e3_info_t *h, int y)
{
	char buf[40];
	sbuf_t b;
	const char *word = v->ch.mode == RADIO_MODE_M17 ? "M17" : v->ch.mode == RADIO_MODE_DMR ? "DMR" :
		v->ch.mode == RADIO_MODE_P25 ? "P25" : v->ch.mode == RADIO_MODE_NXDN ? "NXDN" : v->am ? "AM" : "FM";
	int x = tag(0, y, word, ui_col.pill_fg, ui_col.idle);
	if (v->ch.mode == RADIO_MODE_M17) {
#if CONFIG_M17
		sb_init(&b, buf, sizeof buf);
		sb_str(&b, "CAN ");
		sb_u32(&b, v->m17.can, 1);
		x = item(x, y, buf, ui_col.fg);
#endif
		if (h->codec[0])
			x = item(x, y, h->codec, ui_col.fg);
#if CONFIG_M17 && !CONFIG_M17LINK_RC21
		if (v->m17.tx_dst[0]) {
			sb_init(&b, buf, sizeof buf);
			sb_str(&b, GLYPH_ARROW);
			sb_str(&b, v->m17.tx_dst);
			x = item(x, y, buf, ui_col.fg);
		}
#endif
#if CONFIG_DMR
	} else if (v->ch.mode == RADIO_MODE_DMR) {
		uint8_t cc = v->dmr.active ? v->dmr.cc : v->ch.color_code;
		uint8_t ts = v->dmr.ts ? v->dmr.ts : v->ch.timeslot;
		sb_init(&b, buf, sizeof buf);
		sb_str(&b, "CC");
		sb_u32(&b, cc, 1);
		x = item(x, y, buf, ui_col.fg);
		sb_init(&b, buf, sizeof buf);
		sb_str(&b, "TS");
		sb_u32(&b, ts, 1);
		x = item(x, y, buf, ui_col.fg);
		if (v->dmr.target_id != 0) {
			sb_init(&b, buf, sizeof buf);
			sb_str(&b, v->dmr.target_private ? "" : "TG ");
			sb_u32(&b, v->dmr.target_id, 1);
			x = item(x, y, buf, ui_col.fg);
			if (v->dmr.target_name[0] && !ui_name_is_id(v->dmr.target_name, v->dmr.target_id, v->dmr.target_private))
				x = item(x, y, v->dmr.target_name, ui_col.dim);
		}
#endif
	} else if (v->am || v->bcast) {
		// the air band (AM) and broadcast FM: receive only, no tone or width to set; the words RadioFoundry's chips use
		x = item(x, y, v->am ? TR(HOME_CHIP_AIR_BAND_AM, "Air Band AM") : TR(HOME_CHIP_BROADCAST_FM, "Broadcast FM"),
			ui_col.fg);
		if (v->am) {
			char sq[8];
			sbuf_t q;
			sb_init(&q, sq, sizeof sq);
			sb_str(&q, "SQ");
			sb_u32(&q, v->squelch, 1);
			x = item(x, y, sq, ui_col.fg);
		}
		if (!v->vfo)	// on the VFO the name row already says so
			x = item(x, y, TR(WORD_RX_ONLY, "RX only"), ui_col.warn);
	} else if (v->ch.mode == RADIO_MODE_FM) {
		x = item(x, y, v->ch.bw == RADIO_BW_25K ? "25k" : "12.5k", ui_col.fg);
		// The tones only when set: T the one sent, R the one the squelch waits for, one "T/R" when they match
		bool tt = v->ch.tx_tone.type != TONE_NONE, rt = v->ch.rx_tone.type != TONE_NONE;
		bool same = tt && rt && v->ch.tx_tone.type == v->ch.rx_tone.type && v->ch.tx_tone.value == v->ch.rx_tone.value;
		if (tt) {
			sb_init(&b, buf, sizeof buf);
			sb_str(&b, same ? "T/R " : "T ");
			sb_tone(&b, &v->ch.tx_tone);
			x = item(x, y, buf, ui_col.fg);
		}
		if (rt && !same) {
			sb_init(&b, buf, sizeof buf);
			sb_str(&b, "R ");
			sb_tone(&b, &v->ch.rx_tone);
			x = item(x, y, buf, ui_col.fg);
		}
	}
	if (v->ch.rx_only && !v->am && !v->bcast)
		x = item(x, y, TR(WORD_RX_ONLY, "RX only"), ui_col.warn);
#if CONFIG_M17LINK_RC21
	else if (!v->am && !v->bcast && !h->rx_only)
		x = item(x, y, ui_power_name(v->power, v->ch.tx_hz), ui_col.dim);	// the power PTT would use
#endif
	(void)x;
	return y + ui_layout.small->h + 3;
}

// The status line: what the operator must know before PTT (an RX-only build, host TX armed) and the computer link
// with its data activity. The M17 KISS host link is a computer's: DATA ONLY is always the host's, never the radio's
// own, so the line names the host. Empty when there is nothing to say; its place is kept, so nothing below moves
static E3_ROW int draw_status_row(const radio_view_t *v, const e3_info_t *h, int y)
{
	const font_t *f = ui_layout.tiny;
	char buf[64];
	sbuf_t b;
	sb_init(&b, buf, sizeof buf);
	color_t c = ui_col.dim;
	if (h->rx_only) {
		sb_str(&b, TR(M17H_HOME_RX_ONLY, "RX only"));
		c = ui_col.warn;
	}
	if (h->host_armed && !h->rx_only) {
		// armed says linked as well: one phrase, so the counts still fit
		if (buf[0])
			sb_str(&b, "  ");
		sb_str(&b, TR(M17H_HOME_HOST_TX, "Host TX armed"));
		c = ui_col.warn;
	}
#if CONFIG_M17LINK_KISS
	if (h->host) {
		if (!h->host_armed || h->rx_only) {
			if (buf[0])
				sb_str(&b, "  ");
			sb_str(&b, TR(M17H_HOME_HOST, "Host"));
			sb_chr(&b, ' ');
			sb_str(&b, TR(M17H_HOME_HOST_ON, "Linked"));
		}
		sb_str(&b, "  RX ");
		sb_u32(&b, h->link.rx_frames, 1);
		sb_str(&b, "  TX ");
		sb_u32(&b, h->link.tx_sent + h->link.tx_stream_frames, 1);
		if ((h->link.tx_valid & UI_M17L_TXV_ON_AIR) && h->link.on_air) {
			sb_str(&b, "  ");
			sb_str(&b, TR(SIG_VALUE_ON_AIR, "On air"));
		}
		if (c == ui_col.dim)
			c = ui_col.fg;
	}
#endif
#if CONFIG_M17LINK_RC23 && CONFIG_M17LINK_RC21
	// RC2.3 (overlay 1696): "Telemetry dry run" while a sharing mode is chosen, "New peer report" until it is read
	uint8_t tc = m17t_home_status(&b, buf[0] == '\0');
	if (tc == 2 || (tc == 1 && c == ui_col.dim))
		c = tc == 2 ? ui_col.warn : ui_col.fg;
#endif
	(void)v;
	if (buf[0])
		at_start(h, f, y, buf, gfx_width(), c);
#if CONFIG_M17LINK_RC21
	else
		return y;	// RC2.1: an empty status line takes no room (the screen below moves up)
#endif
	return y + f->h + 2;
}

// ------------------------------------------------------------------ signal meter

// The receiver's level now: label and state word, the value, then the bar and its scale. Height: small + 10 + tiny + 6
static int draw_meter(const radio_view_t *v, const e3_info_t *h, int y)
{
	const ui_layout_t *L = &ui_layout;
	int w = gfx_width();
	bool rx = v->state == RS_RX;
	e3m_state_t st = e3m_state(v->rssi_dbm, rx, v->state == RS_TX, v->rx_sleeping);
	bool valid = st == E3M_QUIET || st == E3M_SIGNAL;
	char buf[40];
	sbuf_t b;

	// The label row: "RSSI" and what the reading is, the value at the end
	// Every state has its word or its sign, not only its color: "Receiving"; nothing and grey segments for the level
	// with the squelch closed; "TX" and outlines while transmitting (the receiver does not measure, and no transmit
	// level is shown); "Power saving" and "--" while battery save has the receiver off; "--" with no reading
	const char *word = "";
	color_t wc = ui_col.dim;
	switch (st) {
	case E3M_SIGNAL: word = TR(STATE_RECEIVING, "Receiving"); wc = ui_col.rx; break;
	case E3M_TX: word = "TX"; wc = ui_col.tx; break;
	case E3M_ASLEEP: word = TR(SET_ROW_POWER_SAVING, "Power saving"); break;
	default: break;
	}
#if CONFIG_M17LINK_RC21
	// the receiver's level now; the RX block above names the reception and its time, so no state word here (power
	// saving keeps its word). Not drawn while transmitting: the TX block has the timer
	if (st == E3M_SIGNAL)
		word = "";
	const char *rssi_word = TR(ZRC21_HOME_LIVE, "Live RSSI");
#endif
	sb_init(&b, buf, sizeof buf);
	if (st == E3M_TX) {
		sb_mmss(&b, v->tx_elapsed_ms / 1000u);	// how long the transmitter has been on, not what it sends
	} else {
		dbm_text(&b, v->rssi_dbm, valid);
	}
	int vw = at_end(h, L->small, y, buf, st == E3M_TX ? ui_col.tx : valid ? ui_col.fg : ui_col.dim);
	sb_init(&b, buf, sizeof buf);
	if (h->rtl && word[0]) {	// the word first, so the line is a right-to-left paragraph and RSSI a word in it
		sb_str(&b, word);
		sb_str(&b, "  ");
	}
#if CONFIG_M17LINK_RC21
	sb_str(&b, rssi_word);
#else
	sb_str(&b, "RSSI");
#endif
	if (!h->rtl && word[0]) {
		sb_str(&b, "  ");
		sb_str(&b, word);
	}
	at_start(h, L->tiny, y + L->small->ascent - L->tiny->ascent, buf, w - vw - L->tiny->w, wc);
	y += L->small->h + 1;

	// The bar: 20 segments of 3 dB; lit green while receiving, grey for the band's level with the squelch closed,
	// outlines only without a reading. The lit count moves to a neighbour only past the edge (no flicker)
	int lit = 0;
	if (valid) {
		lit = e3m_level(v->rssi_dbm, meter_prev);
		meter_prev = (int8_t)lit;
	} else {
		meter_prev = -1;
	}
	int pitch = w / E3M_SEGS, bh = 10;
	color_t on = st == E3M_SIGNAL ? ui_col.rx : ui_col.dim;
	for (int i = 0; i < E3M_SEGS; i++) {
		int x = i * pitch;
		if (i < lit)
			gfx_fill(x, y, pitch - 2, bh, on);
		else
			gfx_rect(x, y, pitch - 2, bh, ui_col.line);
	}
	y += bh + 1;
#if CONFIG_M17LINK_RC21
	return y + 3;	// RC2.1: the compact meter, no scale row
#endif
	// The scale: a tick every 20 dB, labeled in dBm, the bar's own units
	if (st == E3M_TX) {
		sb_init(&b, buf, sizeof buf);
		if (v->tot_s) {
			uint32_t el = v->tx_elapsed_ms / 1000u;
			sb_mmss(&b, el < v->tot_s ? v->tot_s - el : 0);
			sb_str(&b, TR(ACTIVITY_BODY_LEFT_OF, " left of "));
			sb_mmss(&b, v->tot_s);
		}
		if (buf[0])
			at_start(h, L->tiny, y + 3, buf, w, ui_col.dim);
	} else {
		for (int k = 0; k <= 3; k++) {
			int dbm = E3M_MIN_DBM + k * 20;
			int x = k == 3 ? w - 1 : (dbm - E3M_MIN_DBM) * w / (E3M_MAX_DBM - E3M_MIN_DBM);
			gfx_vline(x, y, 3, ui_col.dim);
			sb_init(&b, buf, sizeof buf);
			sb_i32(&b, dbm);
			int lw = gfx_text_width(L->tiny, buf);
			int lx = k == 0 ? 0 : k == 3 ? w - lw : x - lw / 2;
			gfx_text(L->tiny, lx, y + 3, buf, ui_col.dim);
		}
	}
	return y + 3 + L->tiny->h + 2;
}

// ------------------------------------------------------------------ last heard

#if CONFIG_M17LINK_RC21
// A label and its value in reading order from the inner edge x (from the left in a left-to-right UI, from the right
// in a right-to-left one); the value (a level, a count) is drawn left to right as it is. Returns the next inner x
static int pair(const e3_info_t *h, int x, int y, const char *label, const char *value, color_t lc, color_t vc)
{
	const font_t *f = ui_layout.tiny;
	char out[24];
	int lw = disp_fit(f, label, gfx_width() / 3, out, sizeof out);
	int vw = gfx_text_width(f, value);
	if (h->rtl) {
		gfx_text(f, gfx_width() - x - lw, y, out, lc);
		gfx_text(f, gfx_width() - x - lw - f->w - vw, y, value, vc);
	} else {
		gfx_text(f, x, y, out, lc);
		gfx_text(f, x + lw + f->w, y, value, vc);
	}
	return x + lw + f->w + vw + 2 * f->w;
}

// The last station's levels as this radio measured them, never the signal now: "Last" its last transmission's (the
// link-quality collector) or, for a station heard only by a message, that message's own level at reception
// (RECEPTION_METADATA.md); "Avg" its recent average. A short meter of the last level at the end side. "--" for a value
// not measured. Dimmed once stale (the age is on the line above); a silent station is never called disconnected
static __attribute__((noinline)) int draw_levels(const e3_info_t *h, int y, bool fresh)
{
	const font_t *f = ui_layout.tiny;
	bool has_last = false, has_avg = false;
	int last = 0, avg = 0;
#if CONFIG_M17LINK_LINKQ
	ui_linkq_t q;
	if (ui_svc_m17_linkq(h->heard_addr, &q)) {
		has_last = (q.valid & UI_LQ_RSSI) != 0;
		last = q.rssi_dbm;
		has_avg = (q.valid & UI_LQ_RSSI_AVG) != 0;
		avg = q.rssi_avg_dbm;
	}
#endif
#if CONFIG_M17LINK_APPS
	if (!has_last && h->last != NULL && h->last->peer == h->heard_addr && (h->last->tok & M17L_RXM_RSSI)) {
		has_last = true;
		last = m17l_rxm_rssi(h->last->tok);
	}
#endif
	char v1[12], v2[12];
	sbuf_t b;
	sb_init(&b, v1, sizeof v1);
	dbm_text(&b, last, has_last);
	sb_init(&b, v2, sizeof v2);
	dbm_text(&b, avg, has_avg);
	color_t vc = fresh ? ui_col.fg : ui_col.dim;
	int x = pair(h, 0, y, TR(ZRC21_HOME_LAST, "Last"), v1, ui_col.dim, has_last ? vc : ui_col.dim);
	x = pair(h, x, y, TR(ZRC21_HOME_AVG, "Avg"), v2, ui_col.dim, has_avg ? vc : ui_col.dim);
	// ten segments of 6 dB, the big meter's scale (-120 to -60 dBm)
	int segs = 10, pitch = 6, mw = segs * pitch;
	if (x + mw <= gfx_width()) {
		int lit = has_last ? e3m_level(last, -1) / 2 : 0;
		int mx = h->rtl ? 0 : gfx_width() - mw, my = y + 2, mh = f->h - 5;
		for (int i = 0; i < segs; i++) {
			int sx = h->rtl ? mx + (segs - 1 - i) * pitch : mx + i * pitch;
			if (i < lit)
				gfx_fill(sx, my, pitch - 1, mh, fresh ? ui_col.rx : ui_col.dim);
			else
				gfx_rect(sx, my, pitch - 1, mh, ui_col.line);
		}
	}
	return y + f->h + 2;
}

// A sent message's state color: green a receipt, amber still waiting, red failed or refused, grey unknown, white sent
static color_t msg_color(uint8_t st)
{
	switch (st) {
	case M17L_MSG_DELIVERED: return ui_col.rx;
	case M17L_MSG_QUEUED: case M17L_MSG_SENDING: return ui_col.warn;
	case M17L_MSG_FAILED: return ui_col.tx;
#if CONFIG_M17LINK_RELIABLE
	case M17L_MSG_AWAITING: return ui_col.warn;
	case M17L_MSG_REJECTED: case M17L_MSG_EXPIRED: return ui_col.tx;
	case M17L_MSG_UNKNOWN: return ui_col.dim;
#endif
	default: return ui_col.fg;
	}
}
#endif


// The last station heard, how long ago, and its average signal as this radio measured it over that station's
// transmissions (the link-quality collector). Only what was measured: no average, no line. Phase 25B: while an M17
// call is open the row is the call itself ("Receiving", its caller or "Unknown station" before the LSF, and what it
// carries), with no average beside it: the meter above is the signal now. An average older than E3H_FRESH_MS is left
// out and the station is dimmed (expired), its age still shown
static E3_ROW int draw_heard(const e3_info_t *h, int y)
{
	const ui_layout_t *L = &ui_layout;
	char buf[48];
	sbuf_t b;
	int ty = y + L->small->ascent - L->tiny->ascent;
	if (h->now) {
		// the current reception: its type at the end, the caller after the state word
#if CONFIG_M17LINK_RC21
		if (h->heard[0])
			ty = y + L->medium->ascent - L->tiny->ascent;	// the words on the large caller's baseline
#endif
		const char *what = "";
#if CONFIG_M17
		switch (h->rx_state) {
		case RADIO_M17_RX_VOICE: what = TR(M17_STATE_VOICE, "Voice"); break;
		case RADIO_M17_RX_VOICE_DATA: what = TR(M17_STATE_VOICE_DATA, "Voice + data"); break;
		case RADIO_M17_RX_DATA: what = TR(M17_STATE_DATA, "Data"); break;
		default: break;
		}
#endif
		int aw = what[0] ? at_end(h, L->tiny, ty, what, ui_col.rx) + L->tiny->w : 0;
		int lx = at_start(h, L->tiny, ty, TR(STATE_RECEIVING, "Receiving"), gfx_width() - aw, ui_col.rx);
		const char *who = h->heard[0] ? h->heard : TR(M17A_B_UNKNOWN, "Unknown station");
#if CONFIG_M17LINK_RC21
		const font_t *wf = h->heard[0] ? L->medium : L->tiny;	// RC2.1: the caller, prominent
#else
		const font_t *wf = h->heard[0] ? L->small : L->tiny;
#endif
		int lw = h->rtl ? gfx_width() - lx : lx;
		int room = gfx_width() - lw - aw - L->tiny->w;
		char out[24];
		int cw = disp_fit(wf, who, room, out, sizeof out);
		int cx = h->rtl ? lx - L->tiny->w - cw : lw + L->tiny->w;
		if (cw > 0 && cx >= 0 && cx + cw <= gfx_width())
			gfx_text(wf, cx, h->heard[0] ? y : ty, out, h->heard[0] ? ui_col.fg : ui_col.dim);
#if CONFIG_M17LINK_RC21
		return y + (h->heard[0] ? wf->h : L->small->h) + 2;
#else
		return y + L->small->h + 2;
#endif
	}
#if CONFIG_M17LINK_RC21
	const char *label = TR(ZRC21_HOME_LAST_RX, "Last RX");
#else
	const char *label = TR(M17H_HOME_LAST, "Last heard");
#endif
	if (!h->heard[0]) {
		sb_init(&b, buf, sizeof buf);
		sb_str(&b, label);
		sb_str(&b, "  ");
		sb_str(&b, TR(M17H_HOME_NOBODY, "Nobody yet"));
		at_start(h, L->tiny, y + 2, buf, gfx_width(), ui_col.dim);
		return y + L->small->h + 2;
	}
	bool fresh = e3h_fresh(h->heard_age_ms);
#if CONFIG_M17LINK_RC21
	ty = y + L->medium->ascent - L->tiny->ascent;
#endif
	sb_init(&b, buf, sizeof buf);
	sb_age_long(&b, h->heard_age_ms);
	int aw = at_end(h, L->tiny, ty, buf, ui_col.dim);
	int lx = at_start(h, L->tiny, ty, label, gfx_width() - aw, ui_col.dim);
	// the callsign left to right, after the label on the inside
	int lw = h->rtl ? gfx_width() - lx : lx;
#if CONFIG_M17LINK_RC21
#define HEARD_F	(L->medium)	// RC2.1: the last station, prominent; the label and age on its baseline
#else
#define HEARD_F	(L->small)
#endif
	int cw = gfx_text_width(HEARD_F, h->heard);
	int cx = h->rtl ? lx - L->tiny->w - cw : lw + L->tiny->w;
	if (cx >= 0 && cx + cw <= gfx_width())
		gfx_text(HEARD_F, cx, y, h->heard, fresh ? ui_col.fg : ui_col.dim);
	y += HEARD_F->h + 1;
#undef HEARD_F
#if CONFIG_M17LINK_RC21
	return draw_levels(h, y, fresh);
#endif
#if CONFIG_M17LINK_LINKQ
	ui_linkq_t q;
	if (fresh && ui_svc_m17_linkq(h->heard_addr, &q) && (q.valid & UI_LQ_RSSI_AVG)) {
		char val[40];
		sb_init(&b, val, sizeof val);
		sb_i32(&b, q.rssi_avg_dbm);
		sb_str(&b, " dBm");
		size_t dbm_len = strlen(val);
		if ((q.valid & UI_LQ_FRAMES) && q.frames) {
			// frames counted and missing, as the collector counted them: a count, not a rate or a score
			sb_str(&b, "  ");
			sb_u32(&b, q.frames_lost, 1);
			sb_chr(&b, '/');
			sb_u32(&b, q.frames, 1);
			sb_str(&b, TR(M17A_LT_LOST, " lost "));
		}
		// "Average from 4X1ABC": the station's, as this radio measured it; never the signal now
		char lab[32];
		sb_init(&b, lab, sizeof lab);
		sb_str(&b, TR(M17H_HOME_AVG_FROM, "Average from "));
		sb_str(&b, h->heard);
		// too long for the line (a long callsign, a long translation): the frame count goes, never part of the label
		if (gfx_text_width(L->tiny, lab) + L->tiny->w + gfx_text_width(L->tiny, val) > gfx_width())
			val[dbm_len] = '\0';
		int vw = at_end(h, L->tiny, y, val, ui_col.dim);
		at_start(h, L->tiny, y, lab, gfx_width() - vw - L->tiny->w, ui_col.dim);
		y += L->tiny->h + 1;
	}
#endif
	return y + 1;
}

// ------------------------------------------------------------------ messages

#if CONFIG_M17LINK_APPS
// The newest message either way: who (from or to) and when, the text, and for mine what is known of its delivery
static E3_ROW void draw_messages(const e3_info_t *h, int y, int bottom)
{
	const ui_layout_t *L = &ui_layout;
	char buf[48];
	sbuf_t b;
	// the header: the label and the unread count, in words as well as in green
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, TR(M17H_HOME_MSGS, "Messages"));
	if (h->unread > 0) {
		sb_str(&b, "  ");
		if (h->unread > 99)
			sb_str(&b, "99+");
		else
			sb_u32(&b, (uint32_t)h->unread, 1);
		sb_str(&b, TR(HUB_VALUE_NEW, " new"));
	}
	at_start(h, L->tiny, y, buf, gfx_width(), h->unread > 0 ? ui_col.rx : ui_col.dim);
	y += L->tiny->h + 2;
	const m17l_msg_t *m = h->last;
	uint32_t age = h->last_age_ms;
	bool mine = h->mine != NULL && (m == NULL || (int32_t)(h->mine->at_ms - m->at_ms) > 0);
	if (mine) {
		m = h->mine;
		age = h->mine_age_ms;
	}
	if (m == NULL || y + L->small->h > bottom) {
		if (m == NULL && y + L->small->h <= bottom)
			at_start(h, L->tiny, y, TR(MSG_EMPTY, "No messages yet"), gfx_width(), ui_col.dim);
		return;
	}
	// from or to whom, and how long ago
	char call[12];
	m17l_addr_text(m->peer, call);
	sb_init(&b, buf, sizeof buf);
	sb_age_long(&b, age);
	int aw = at_end(h, L->tiny, y + L->small->ascent - L->tiny->ascent, buf, ui_col.dim);
	int lx = at_start(h, L->tiny, y + L->small->ascent - L->tiny->ascent,
		mine ? TR(M17A_TO, "To ") : TR(M17A_FROM, "From "), gfx_width() - aw, ui_col.dim);
	int cw = gfx_text_width(L->small, call);
	int cx = h->rtl ? lx - L->tiny->w - cw : lx + L->tiny->w;
	if (cx >= 0 && cx + cw <= gfx_width() - (h->rtl ? 0 : aw))
		gfx_text(L->small, cx, y, call, mine || !(m->flags & M17L_MSG_F_UNREAD) ? ui_col.fg : ui_col.rx);
	y += L->small->h;
	if (y + L->small->h > bottom)
		return;
	// a station's status report with no words: "(status)" in the UI's language, with the messenger's own word for the
	// type (Message info, M17A_MI_T_STATUS), so no new translation key and no other image changes
	bool bare = (m->flags & M17L_MSG_F_STATUS) && m->text[0] == '\0';
	const char *t = m->text;
	if (bare) {
		sb_init(&b, buf, sizeof buf);
		sb_chr(&b, '(');
		sb_str(&b, TR(M17A_MI_T_STATUS, "status"));
		sb_chr(&b, ')');
		t = buf;
	}
	text_line(L->small, t, y, bare ? ui_col.dim : ui_col.fg);
	y += L->small->h + 1;
	if (!mine || y + L->tiny->h > bottom)
		return;
#if CONFIG_M17LINK_RC21
	// the state in its color, and the transmissions on air when there were more than one (never a read receipt: a
	// receipt says the station's radio got it)
	color_t c = msg_color(m->state);
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, ui_m17a_msg_status(m));
#if CONFIG_M17LINK_RELIABLE
	if (m->tries > 1) {
		sb_str(&b, TR(ZRC21_HOME_ATTEMPT, ", attempt "));
		sb_u32(&b, m->tries, 1);
	}
#endif
	at_start(h, L->tiny, y, buf, gfx_width(), c);
#else
	color_t c = m->state == M17L_MSG_DELIVERED ? ui_col.rx : m->state == M17L_MSG_FAILED ? ui_col.warn : ui_col.dim;
	at_start(h, L->tiny, y, ui_m17a_msg_status(m), gfx_width(), c);
#endif
}
#endif

#if CONFIG_M17LINK_RC21 && CONFIG_M17LINK_ROLE
// ------------------------------------------------------------------ role panel (RC2.1, overlay 1690)
// With the Gateway or PC / Terminal role the home's lower half shows the host link instead of the signal meter, the
// last station and the newest message: the operator of a gateway radio looks for the session, the authorization and
// the traffic. Every value from the role module's snapshot (m17r_svc_status); one without its valid bit says UNKNOWN.
// The Handheld home is unchanged. Read only: drawing it changes nothing
// What the panel shows, copied out of the role module's snapshot (about 100 bytes) by a helper of its own, so that
// snapshot never sits on the home's drawing frame: the UI task's free stack keeps its floor (firmware/stack_floors.json)
typedef struct {
	uint8_t role, auth;
	bool sess_valid, session, chan_valid, rx_active, channel_busy, last_valid, cnt_valid, own_valid;
	uint8_t link, ack_owner;
	uint32_t rx, tx, last_age_ms;
} role_home_t;

static __attribute__((noinline)) bool role_snapshot(role_home_t *r)
{
	m17l_gwstat_t g;
	if (!m17r_svc_status(&g) || g.role == M17L_DEVROLE_HANDHELD)
		return false;
	r->role = g.role;
	r->auth = g.auth;
	r->sess_valid = (g.valid & M17L_GWS_V_SESSION) != 0;
	r->session = g.session;
	r->chan_valid = (g.valid & M17L_GWS_V_CHANNEL) != 0;
	r->rx_active = g.rx_active;
	r->channel_busy = g.channel_busy;
	r->last_valid = (g.valid & M17L_GWS_V_LAST_RX) != 0;
	r->cnt_valid = (g.valid & M17L_GWS_V_COUNTERS) != 0;
	r->own_valid = (g.valid & M17L_GWS_V_OWNER) != 0;
	r->link = g.link;
	r->ack_owner = g.ack_owner;
	r->last_age_ms = g.last_rx_age_ms;
	r->rx = g.rx_packets + g.rx_lsf;
	r->tx = g.tx_packets + g.tx_streams;
	return true;
}

static int role_row(const e3_info_t *h, int y, const char *label, const char *value, color_t c)
{
	const ui_layout_t *L = &ui_layout;
	int vw = at_end(h, L->small, y, value, c);
	at_start(h, L->small, y, label, gfx_width() - vw - L->small->w, ui_col.dim);
	return y + L->small->h;
}

// The Latin letters of t in capitals (a status word in the large style); other scripts as they are
static void upper(char *out, size_t cap, const char *t)
{
	size_t i = 0;
	for (; t[i] && i + 1 < cap; i++)
		out[i] = t[i] >= 'a' && t[i] <= 'z' ? (char)(t[i] - 'a' + 'A') : t[i];
	out[i] = '\0';
}

static __attribute__((noinline)) void draw_role_panel(const e3_info_t *h, const role_home_t *g, int y, int bottom)
{
	const ui_layout_t *L = &ui_layout;
	const char *unk = TR(M17X_UNKNOWN, "UNKNOWN");
	char buf[24];
	sbuf_t b;
	bool gw = g->role == M17L_DEVROLE_GATEWAY;
	bool up = g->sess_valid && g->session;
	// The state first and large: CONNECTED, DEGRADED (the gateway metadata's degraded or held link) or NOT CONNECTED,
	// in words as well as in color, the role beside it. A role is never a permission to transmit (Host TX below)
	bool degraded = gw && up && g->own_valid && g->link != M17L_LINK_CONNECTED;
	upper(buf, sizeof buf, !g->sess_valid ? unk : !up ? TR(M17X_H_NO_HOST, "not connected") :
		degraded ? TR(ZRC21_HOME_DEGRADED, "degraded") : TR(M17X_C_HOST_ON, "connected"));
	int ty = y + L->medium->ascent - L->tiny->ascent;
	int rw = at_end(h, L->tiny, ty, gw ? TR(M17R_ROLE_GATEWAY, "Gateway") : TR(M17R_ROLE_PC, "PC / Terminal"),
		ui_col.dim) + L->tiny->w;
	at_start(h, L->medium, y, buf, gfx_width() - rw, up && !degraded ? ui_col.rx : ui_col.warn);
	y += L->medium->h + 3;
	if (y + L->small->h <= bottom)
		y = role_row(h, y, gw ? TR(M17X_H_HOST, "Host") : TR(ZRC21_HOME_KISS, "KISS session"), !g->sess_valid ? unk :
			g->session ? TR(M17X_C_HOST_ON, "connected") : TR(M17X_H_NO_HOST, "not connected"),
			up ? ui_col.rx : ui_col.warn);
	if (y + L->small->h <= bottom) {
		const char *a = !g->sess_valid ? unk : g->auth == M17L_AUTH_ARMED ? TR(M17X_H_ARMED, "ARMED") :
			g->auth == M17L_AUTH_ASKED ? TR(M17X_H_ASKED, "asked") : g->auth == M17L_AUTH_INHIBITED ?
			TR(M17X_H_INHIBITED, "TX inhibit") : TR(ZRC21_HOME_DISARMED, "DISARMED");
		y = role_row(h, y, TR(M17X_H_HOST_TX, "Host TX"), a, g->auth == M17L_AUTH_ARMED ? ui_col.warn : ui_col.fg);
	}
	if (gw && g->own_valid && y + L->small->h <= bottom)
		y = role_row(h, y, TR(ZRC21_HOME_RECEIPTS, "Receipts by"), g->ack_owner == M17L_OWNER_HOST ?
			TR(ZRC21_HOME_OWNER_HOST, "host") : TR(ZRC21_HOME_OWNER_RADIO, "this radio"), ui_col.fg);
	if (gw && y + L->small->h <= bottom) {
		const char *c = !g->chan_valid ? unk : g->rx_active ? TR(M17X_H_RX, "receiving") :
			g->channel_busy ? TR(M17X_H_BUSY, "busy") : TR(M17X_H_IDLE, "idle");
		y = role_row(h, y, TR(M17X_H_CHANNEL, "Channel"), c, ui_col.fg);
	}
	if (y + L->small->h <= bottom) {
		sb_init(&b, buf, sizeof buf);
		if (g->cnt_valid) {
			sb_u32(&b, g->rx, 1);
			sb_str(&b, " / ");
			sb_u32(&b, g->tx, 1);
		} else {
			sb_str(&b, unk);
		}
		y = role_row(h, y, TR(M17X_H_RXTX, "RX / TX"), buf, ui_col.fg);
	}
	if (gw && y + L->small->h <= bottom) {
		// the station this radio's receiver heard last, as the handheld home names it (gather: the link quality
		// cache); no second callsign formatting on this frame (its snprintf is the UI task's deepest call)
		bool known = g->last_valid && h->heard[0] != '\0';
		y = role_row(h, y, TR(M17X_H_LAST, "Last station"), known ? h->heard : TR(M17X_H_NONE_YET, "none yet"), ui_col.fg);
	}
	if (!gw && y + L->small->h <= bottom) {
		// the last reception the role module recorded, as an age; none yet: "none yet"
		sb_init(&b, buf, sizeof buf);
		if (g->last_valid)
			sb_age_long(&b, g->last_age_ms);
		(void)role_row(h, y, TR(ZRC21_HOME_LAST_ACT, "Last activity"), g->last_valid ? buf : TR(M17X_H_NONE_YET, "none yet"),
			ui_col.fg);
	}
}

// false: the Handheld role (or no role module): the usual home. Its own frame, so draw_e3's stays as it was
static __attribute__((noinline)) bool draw_role_home(const e3_info_t *h, int y, int bottom)
{
	role_home_t rh;
	if (!role_snapshot(&rh))
		return false;
	draw_role_panel(h, &rh, y, bottom);
	return true;
}
#endif

// ------------------------------------------------------------------ the screen

#if CONFIG_M17LINK_RC21
// ------------------------------------------------------------------ RC2.1 layout
// Time since this screen saw the receiver open (the radio keeps no start time for a reception); restarts each time
static uint32_t rx_t0;
static uint32_t rx_seconds(bool rx)
{
	if (!rx) {
		rx_t0 = 0;
		return 0;
	}
	uint32_t t = hal_millis();
	if (rx_t0 == 0)
		rx_t0 = t ? t : 1u;
	return (t - rx_t0) / 1000u;
}

// One large line: a name or callsign at the start side (fitted, its own direction) and a value at the end side
// (a timer, drawn left to right). Returns the line's bottom
static int big_line(const e3_info_t *h, int y, const char *text, const font_t *tf, color_t tc, const char *val,
	const font_t *vf, color_t vc)
{
	int asc = vf->ascent > tf->ascent ? vf->ascent : tf->ascent;
	int vd = vf->h - vf->ascent, td = tf->h - tf->ascent;
	int vw = val[0] ? at_end(h, vf, y + asc - vf->ascent, val, vc) : 0;
	char out[24];
	int tw = disp_fit(tf, text, gfx_width() - vw - tf->w, out, sizeof out);
	gfx_text(tf, h->rtl ? gfx_width() - tw : 0, y + asc - tf->ascent, out, tc);
	return y + asc + (vd > td ? vd : td) + 1;
}

// The channel and its frequency on one line (RX, TX): the name at the start, the frequency at the end
static int chan_line(const radio_view_t *v, const e3_info_t *h, int y, uint32_t hz)
{
	const ui_layout_t *L = &ui_layout;
	char f[16];
	sbuf_t b;
	int fw = 0;
	if (hz) {	// 0: the frequency is on a line of its own (TX)
		sb_init(&b, f, sizeof f);
		sb_freq(&b, hz);
		sb_str(&b, " MHz");
		fw = at_end(h, L->small, y + L->medium->ascent - L->small->ascent, f, ui_col.fg) + L->small->w;
	}
	const char *name = v->vfo ? "VFO" : v->ch.name;
	if (name[0])
		at_start(h, L->medium, y, name, gfx_width() - fw, ui_col.fg);
	return y + L->medium->h + 2;
}

// Receiving: the caller (large) and how long (large, green); to whom and what it carries; the live level and meter;
// the channel and frequency. Unknown source: the words say so, the time and level stay
static __attribute__((noinline)) int rx_block(const radio_view_t *v, const e3_info_t *h, int y)
{
	const ui_layout_t *L = &ui_layout;
	char t[8];
	sbuf_t b;
	sb_init(&b, t, sizeof t);
	sb_mmss(&b, rx_seconds(true));
	bool known = h->now && h->heard[0];
	const char *who = known ? h->heard : h->now ? TR(M17A_B_UNKNOWN, "Unknown station") : TR(STATE_RECEIVING, "Receiving");
	y = big_line(h, y, who, known ? L->large : L->medium, known ? ui_col.fg : ui_col.rx, t, L->large, ui_col.rx);
#if CONFIG_M17
	if (h->now) {
		// "-> All" and the call's type (Voice, Voice + data, Data); RadioFoundry's lines below keep CAN, via and the
		// metadata, without repeating the caller (ui_screens.c, overlay 1691)
		const char *what = "";
		switch (h->rx_state) {
		case RADIO_M17_RX_VOICE: what = TR(M17_STATE_VOICE, "Voice"); break;
		case RADIO_M17_RX_VOICE_DATA: what = TR(M17_STATE_VOICE_DATA, "Voice + data"); break;
		case RADIO_M17_RX_DATA: what = TR(M17_STATE_DATA, "Data"); break;
		default: break;
		}
		(void)(what[0] ? at_end(h, L->small, y, what, ui_col.rx) : 0);
		if (v->m17.dest[0]) {	// the arrow glyph raw at the start side, the destination through the bidi layer after it
			const char *dst = strcmp(v->m17.dest, "ALL") == 0 ? TR(QUICK_VALUE_ALL, "All") : v->m17.dest;
			char out[32];
			int aw = gfx_text_width(L->small, GLYPH_ARROW);
			int tw = disp_fit(L->small, dst, gfx_width() / 2, out, sizeof out);
			int w = gfx_width();
			gfx_text(L->small, h->rtl ? w - aw : 0, y, GLYPH_ARROW, ui_col.fg);
			gfx_text(L->small, h->rtl ? w - aw - tw : aw, y, out, ui_col.fg);
		}
		y += L->small->h + 2;
	}
#endif
	y = draw_meter(v, h, y);
	sep(y);
	return chan_line(v, h, y + 3, v->ch.rx_hz);
}

// Transmitting (RS_TX only: a refused or waiting PTT keeps RadioFoundry's screen): the station called and the
// timer, large; the transmit frequency; the time-out left; the channel's name (the mode row has the power). FM has no station: the channel's name
static __attribute__((noinline)) int tx_block(const radio_view_t *v, const e3_info_t *h, int y)
{
	const ui_layout_t *L = &ui_layout;
	char t[8], f[40];
	sbuf_t b;
	sb_init(&b, t, sizeof t);
	sb_mmss(&b, v->tx_elapsed_ms / 1000u);
	const char *who = v->ch.name[0] && !v->vfo ? v->ch.name : "TX";
	bool dst = false;
#if CONFIG_M17
	if (v->ch.mode == RADIO_MODE_M17 && v->m17.tx_dst[0]) {
		who = strcmp(v->m17.tx_dst, "ALL") == 0 ? TR(QUICK_VALUE_ALL, "All") : v->m17.tx_dst;
		dst = true;
	}
#endif
	if (dst) {
		at_start(h, L->tiny, y, TR(ZRC21_HOME_CALLING, "Calling"), gfx_width(), ui_col.dim);
		y += L->tiny->h;
	}
	y = big_line(h, y, who, dst ? L->large : L->medium, ui_col.fg, t, L->large, ui_col.tx);
	sb_init(&b, f, sizeof f);
	sb_str(&b, "TX ");
	sb_freq(&b, v->ch.tx_hz);
	sb_str(&b, " MHz");
	at_start(h, L->small, y, f, gfx_width(), ui_col.tx);	// the power is in the mode row below
	y += L->small->h + 1;
	if (v->tot_s) {
		uint32_t el = v->tx_elapsed_ms / 1000u;
		sb_init(&b, f, sizeof f);
		sb_mmss(&b, el < v->tot_s ? v->tot_s - el : 0);
		sb_str(&b, TR(ACTIVITY_BODY_LEFT_OF, " left of "));
		sb_mmss(&b, v->tot_s);
		at_start(h, L->tiny, y, f, gfx_width(), ui_col.dim);
		y += L->tiny->h + 1;
	}
	if (dst) {
		sep(y);
		y = chan_line(v, h, y + 3, 0);
	}
	return y;
}

// Quiet: the channel's name large, the frequency large under it (the VFO: the frequency first); the station PTT
// calls on its own line
static __attribute__((noinline)) int idle_block(const radio_view_t *v, const e3_info_t *h, int y)
{
	const ui_layout_t *L = &ui_layout;
	y = draw_place_row(v, h, y);
	if (!v->vfo) {
		y = draw_name_row(v, h, y);
		y = draw_freq_row(v, y, L->large);
	} else {
		y = draw_freq_row(v, y, L->large);
		y = draw_name_row(v, h, y);
	}
	return y;
}

static __attribute__((noinline)) int dest_row(const radio_view_t *v, const e3_info_t *h, int y)
{
#if CONFIG_M17
	const ui_layout_t *L = &ui_layout;
	if (v->ch.mode != RADIO_MODE_M17 || !v->m17.tx_dst[0])
		return y;
	const char *d = strcmp(v->m17.tx_dst, "ALL") == 0 ? TR(QUICK_VALUE_ALL, "All") : v->m17.tx_dst;
	int ty = y + L->medium->ascent - L->tiny->ascent;
	int lx = at_start(h, L->tiny, ty, TR(M17A_TO, "To "), gfx_width() / 3, ui_col.dim);
	int lw = h->rtl ? gfx_width() - lx : lx;
	int cw = gfx_text_width(L->medium, d);
	gfx_text(L->medium, h->rtl ? lx - L->tiny->w - cw : lw + L->tiny->w, y, d, ui_col.fg);
	return y + L->medium->h + 2;
#else
	(void)v;
	(void)h;
	return y;
#endif
}

#if CONFIG_M17LINK_NAV4
// FP3.1: GPS validity at the start side, the chosen Gateway and its connection at the end side; quiet handheld only
// (the Gateway home has its own panel). Drawn only when both fit: the GPS alone else
static __attribute__((noinline)) int now_row(const e3_info_t *h, int y)
{
	const font_t *f = ui_layout.tiny;
	char g[24], w[40], out[40];
	sbuf_t b;
	sb_init(&b, g, sizeof g);
	bool gps = m17t_home_gps(&b);
	int lx = at_start(h, f, y, g, gfx_width() / 2, gps ? ui_col.rx : ui_col.dim);
	int lw = h->rtl ? gfx_width() - lx : lx;
	sb_init(&b, w, sizeof w);
	bool up = m17t_home_gateway(&b);
	int tw = disp_fit(f, w, gfx_width() - lw - f->w, out, sizeof out);
	if (w[0] != '\0')
		gfx_text(f, h->rtl ? 0 : gfx_width() - tw, y, out, up ? ui_col.rx : ui_col.dim);
	return y + f->h + 2;
}
#endif

static void draw_e3(const radio_view_t *v, const ui_state_t *s, int bottom)
{
	const ui_layout_t *L = &ui_layout;
	e3_info_t h;
	gather(v, &h);
	int y = L->strip_h + 3;
	bool rx = v->state == RS_RX, tx = v->state == RS_TX;
	(void)rx_seconds(rx);
	y = tx ? tx_block(v, &h, y) : rx ? rx_block(v, &h, y) : idle_block(v, &h, y);
	sep(y);
	y += 3;
	y = draw_mode_row(v, &h, y);
	if (!rx && !tx)
		y = dest_row(v, &h, y);
#if CONFIG_M17LINK_NAV4
	if (!rx && !tx)
		y = now_row(&h, y);
#endif
	y = draw_status_row(v, &h, y);
	sep(y);
	y += 3;
#if CONFIG_M17LINK_ROLE
	if (draw_role_home(&h, y, bottom))
		return;
#endif
	if (!rx && !tx) {
		int meter_h = L->small->h + 1 + 10 + 4;
		if (y + meter_h > bottom)
			return;
		y = draw_meter(v, &h, y);
		sep(y);
		y += 3;
		if (y + L->medium->h > bottom)
			return;
		y = draw_heard(&h, y);
	}
#if CONFIG_M17LINK_APPS
	// While a banner is up it shows the new message: here only the header with the unread count, never the sender
	// and the text a second time
	if (h.unread >= 0 && y + 3 + L->tiny->h <= bottom) {
		sep(y);
		draw_messages(&h, y + 3, s->banner.kind != UI_BANNER_NONE ? y + 3 + L->tiny->h + 2 : bottom);
	}
#endif
}

// For ui_screens.c: the home's RX block shows the caller and the destination, so RadioFoundry's receive lines leave
// that line out (the conditions of m17l_home_e3_rx)
bool m17l_home_e3_rx_caller(const ui_state_t *s)
{
	return gfx_width() >= E3_MIN_W && gfx_height() >= E3_MIN_H && !s->large_text && !s->entry;
}
#else
// The sections in order down to bottom; a section that does not fit whole is left out with all below it
static void draw_e3(const radio_view_t *v, const ui_state_t *s, int bottom)
{
	const ui_layout_t *L = &ui_layout;
	e3_info_t h;
	gather(v, &h);
	int y = L->strip_h + 3;
	y = draw_place_row(v, &h, y);
	y = draw_freq_row(v, y);
	y = draw_name_row(v, &h, y);
	sep(y);
	y += 3;
	y = draw_mode_row(v, &h, y);
	y = draw_status_row(v, &h, y);
	sep(y);
	y += 3;
	int meter_h = L->small->h + 1 + 10 + 1 + 3 + L->tiny->h + 2;
	if (y + meter_h > bottom)
		return;
	y = draw_meter(v, &h, y);
	sep(y);
	y += 3;
	if (y + L->small->h > bottom)
		return;
	y = draw_heard(&h, y);
#if CONFIG_M17LINK_APPS
	if (h.unread >= 0 && y + 3 + L->tiny->h <= bottom) {
		sep(y);
		draw_messages(&h, y + 3, bottom);
	}
#endif
	(void)s;
}
#endif

static bool fits(void)
{
	return gfx_width() >= E3_MIN_W && gfx_height() >= E3_MIN_H;
}

bool m17l_home_draw(const radio_view_t *v, const ui_state_t *s)
{
	if (!fits() || s->entry || v->monitor || v->scan != 0 || v->hotspot)
		return false;	// RadioFoundry's screens: frequency entry, the monitor, scan, hotspot, a small display
	if (v->state != RS_IDLE && v->state != RS_RX && v->state != RS_TX)
		return false;	// a refused PTT: RadioFoundry's screen says why
	if (v->state == RS_TX && v->aprs_tx)
		return false;	// an APRS beacon on another frequency
	draw_e3(v, s, ui_layout.hint_y - 2);
	return true;
}

bool m17l_home_e3_rx(const radio_view_t *v, const ui_state_t *s, int top)
{
	// the digits being typed are RadioFoundry's place row's (draw_place), as m17l_home_draw declines for them
	if (!fits() || s->large_text || s->entry)
		return false;
	draw_e3(v, s, top - 2);
	return true;
}
#endif
