// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link home screen layouts (Session 3, overlay 0201, CONFIG_M17LINK_HOME): the idle home screen below the
// status strip, in one of three designs for review.
//   1  A, minimal: the channel, its frequency and one mode line, large and centered
//   2  B, technical: every value the radio has, as label and value rows
//   3  C, balanced (recommended): the channel large, frequency and mode chips, then last heard and messages
//   4  D, communication first (Session 3 cycle 2): a large frequency, the channel and its state as chips, then a
//      messages panel (unread, the last message with its sender and age, the last station heard) and the signal and
//      link quality, the latter "not reported" until Session 2's metrics exist
//   5  E, D refined (Phase 11, docs/phase11/HOME_SCREEN_DESIGN_E.md): the newest message either way, mine with its
//      delivery status ("delivered" only on a receipt); the last station heard with the average signal this radio
//      measured from it and how long ago; the signal now, labeled "now". A value the radio has not measured is
//      left out, not shown as "not reported"
// Only the idle screen changes. Receiving, transmitting, a refusal, the monitor, scan, hotspot, dual watch and the
// large-text home keep RadioFoundry's own screens (m17l_home_draw returns false), and the status strip with its
// TX / RX pill, signal and battery is RadioFoundry's in every design. Values the radio does not have are not shown,
// or shown as "-": nothing is made up.
#include "config.h"

// Design E.3 (6) has its own file, core/ui/m17l_home_e3.c (Phase 25A); this one holds A to E
#if CONFIG_M17LINK_HOME && CONFIG_M17LINK_HOME != 6
#include <string.h>
#include "m17link/m17link_hd_ui.h"
#include "ui_screens.h"
#include "ui_svc.h"
#include "gfx.h"
#include "fmt.h"
#include "i18n.h"
#include "hal_time.h"
#include "m17l_home.h"
#if CONFIG_M17LINK_APPS
#include "../../m17link_apps/m17l_rf_apps.h"
uint8_t ui_m17a_unread(void);	// core/m17link/m17link_ui.c
#endif

// What the home screen says, gathered once a draw
typedef struct {
	const char *mode;		// FM, AM, DMR, M17
	char codec[24];			// M17: the radio's own voice, "Voice 3200" or "Voice + Data 1600"; else ""
	bool vd1600;			// that voice is 1600 voice+data
	bool host;			// a computer speaks M17 KISS (last 30 s)
	bool host_armed;		// it may transmit now
	bool remote_tx;			// the operator's Remote TX permission
	bool rx_only;			// an RX-only build
	int unread;			// -1: no Messages application in this build
	int inbox;
	char heard[12];			// the last station heard (M17 applications), "" none
	uint32_t heard_age_ms;
#if CONFIG_M17LINK_HOME >= 4
	const m17l_msg_t *last;		// the newest inbox message, NULL none
	uint32_t last_age_ms;
#endif
#if CONFIG_M17LINK_HOME == 5
	const m17l_msg_t *mine;		// the newest sent message to one station, NULL none
	uint32_t mine_age_ms;
	uint64_t heard_addr;
#endif
} home_info_t;

static void gather(const radio_view_t *v, home_info_t *h)
{
	memset(h, 0, sizeof *h);
	h->mode = v->ch.mode == RADIO_MODE_M17 ? "M17" : v->ch.mode == RADIO_MODE_DMR ? "DMR" :
		  v->ch.mode == RADIO_MODE_P25 ? "P25" : v->ch.mode == RADIO_MODE_NXDN ? "NXDN" : v->am ? "AM" : "FM";
	h->rx_only = M17LINK_RF_OFF;
	h->unread = -1;
#if CONFIG_M17LINK_KISS
	ui_m17link_t l;
	if (ui_svc_m17link(&l)) {
		h->host = l.session;
		h->host_armed = l.armed;
#if CONFIG_M17LINK_TX_GUARD
		h->remote_tx = l.remote_tx;
#endif
#if CONFIG_M17LINK_C2_1600
		h->vd1600 = l.c1600_built && l.c1600_tx;
		if (v->ch.mode == RADIO_MODE_M17)
			str_copy(h->codec, sizeof h->codec,
#if CONFIG_M17LINK_HD_TX
				m17hs_codec() == M17HS_CODEC_IMBE ? TR(M17HF_LIVE, "HD LIVE") :
#endif
				l.c1600_built && l.c1600_tx ?
				TR(M17H_HOME_VD1600, "Voice + Data 1600") : TR(M17H_HOME_V3200, "Voice 3200"));
#endif
	}
#endif
#if CONFIG_M17LINK_APPS
	m17l_apps_t *a = m17l_rf_apps();
	if (a != NULL) {
		h->unread = ui_m17a_unread();
		h->inbox = a->msgr.n_inbox;
		const m17l_station_t *best = NULL;
		for (unsigned i = 0; i < M17L_MSGR_STATIONS; i++) {
			const m17l_station_t *st = &a->msgr.stations[i];
			if (st->addr != 0 && (best == NULL || (int32_t)(st->at_ms - best->at_ms) > 0))
				best = st;
		}
		if (best != NULL) {
			m17l_addr_text(best->addr, h->heard);
#if CONFIG_M17LINK_HOME == 5
			h->heard_addr = best->addr;
#endif
			h->heard_age_ms = a->ops.now_ms(a->ops.ctx) - best->at_ms;
		}
#if CONFIG_M17LINK_HOME >= 4
		h->last = m17l_msgr_inbox_at(&a->msgr, 0);
		if (h->last != NULL)
			h->last_age_ms = a->ops.now_ms(a->ops.ctx) - h->last->at_ms;
#endif
#if CONFIG_M17LINK_HOME == 5
		// Mine: the newest to one station (a message to everyone has no receipt and no conversation)
		for (unsigned i = 0; h->mine == NULL && i < a->msgr.n_sent; i++) {
			const m17l_msg_t *m = m17l_msgr_sent_at(&a->msgr, i);
			if (m != NULL && m->peer != 0xFFFFFFFFFFFFull)
				h->mine = m;
		}
		if (h->mine != NULL)
			h->mine_age_ms = a->ops.now_ms(a->ops.ctx) - h->mine->at_ms;
#endif
	}
#endif
}

#if CONFIG_M17LINK_HOME == 1
// Text centered in the width, shortened to fit
static void center(const font_t *f, int y, const char *s, color_t c)
{
	char fit[48];
	gfx_text_fit(f, s, gfx_width(), fit, sizeof fit);
	gfx_text(f, (gfx_width() - gfx_text_width(f, fit)) / 2, y, fit, c);
}

#endif

#if CONFIG_M17LINK_HOME < 4
static void freq_text(const radio_view_t *v, char *buf, size_t cap)
{
	sbuf_t b;
	sb_init(&b, buf, cap);
	sb_freq(&b, v->ch.rx_hz);
	sb_str(&b, " MHz");
}
#endif

// The TX state in a word when transmitting is not normal, else NULL: what the operator must know before PTT
static const char *tx_word(const home_info_t *h)
{
	if (h->rx_only)
		return TR(M17H_HOME_RX_ONLY, "RX only");
	if (h->host_armed)
		return TR(M17H_HOME_HOST_TX, "Host TX armed");
	return NULL;
}

// ---------------------------------------------------------------- A: minimal
#if CONFIG_M17LINK_HOME == 1
static void draw_a(const radio_view_t *v, const ui_state_t *s, const home_info_t *h)
{
	const ui_layout_t *L = &ui_layout;
	int y = L->strip_h + L->small->h;
	char buf[48];
	center(L->large, y, v->ch.name, ui_col.fg);
	y += L->large->h + 4;
	freq_text(v, buf, sizeof buf);
	center(L->medium, y, buf, ui_col.dim);
	y += L->medium->h + 10;
	sbuf_t b;
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, h->mode);
	if (h->codec[0]) {
		sb_str(&b, " " GLYPH_DOT " ");
		sb_str(&b, h->codec);
	}
	int pw = gfx_text_width(L->small, buf) + 8;
	gfx_pill(L->small, (gfx_width() - pw) / 2, y, L->small->h + 4, buf, ui_col.pill_fg, ui_col.idle);
	y += L->small->h + 14;
	const char *tw = tx_word(h);
	if (tw != NULL) {
		center(L->small, y, tw, ui_col.warn);
		y += L->small->h + 4;
	}
	if (h->unread > 0) {
		sb_init(&b, buf, sizeof buf);
		sb_u32(&b, (uint32_t)h->unread, 1);
		sb_str(&b, h->unread == 1 ? TR(M17H_HOME_NEW1, " new message") : TR(M17H_HOME_NEWN, " new messages"));
		center(L->small, L->hint_y - L->small->h - 6, buf, ui_col.rx);
	}
	(void)s;
}

#endif

// ---------------------------------------------------------------- B: technical
#if CONFIG_M17LINK_HOME == 2
static void row(int *y, const char *label, const char *value, color_t vc)
{
	const font_t *f = ui_layout.tiny;
	int w = gfx_width();
	char fit[40];
	gfx_text(f, 0, *y, label, ui_col.dim);
	int lw = 9 * f->w;
	gfx_text_fit(f, value, w - lw, fit, sizeof fit);
	gfx_text(f, w - gfx_text_width(f, fit), *y, fit, vc);
	*y += f->h + 1;
}

static void draw_b(const radio_view_t *v, const ui_state_t *s, const home_info_t *h)
{
	const ui_layout_t *L = &ui_layout;
	int w = gfx_width(), y = L->strip_h + 2;
	char buf[48];
	sbuf_t b;
	// zone and position, then the channel
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, v->vfo ? "VFO" : v->zone_name);
	gfx_text(L->tiny, 0, y, buf, ui_col.dim);
	if (!v->vfo) {
		sb_init(&b, buf, sizeof buf);
		sb_u32(&b, v->zone_pos + 1u, 1);
		sb_chr(&b, '/');
		sb_u32(&b, v->zone_size, 1);
		gfx_text(L->tiny, w - gfx_text_width(L->tiny, buf), y, buf, ui_col.dim);
	}
	y += L->tiny->h;
	char fit[40];
	gfx_text_fit(L->medium, v->ch.name, w, fit, sizeof fit);
	gfx_text(L->medium, 0, y, fit, ui_col.fg);
	y += L->medium->h + 2;
	gfx_hline(0, y, w, ui_col.line);
	y += 3;

	freq_text(v, buf, sizeof buf);
	row(&y, TR(M17H_HOME_RX, "RX"), buf, ui_col.fg);
	sb_init(&b, buf, sizeof buf);
	sb_split(&b, v->ch.rx_hz, v->ch.tx_hz);
	row(&y, TR(M17H_HOME_SHIFT, "Shift"), buf, ui_col.fg);
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, h->mode);
	if (h->codec[0]) {
		sb_chr(&b, ' ');
		sb_str(&b, h->codec);
	}
	row(&y, TR(M17H_HOME_MODE, "Mode"), buf, ui_col.fg);
	sb_init(&b, buf, sizeof buf);
	if (v->rssi_dbm != 0) {
		sb_i32(&b, v->rssi_dbm);
		sb_str(&b, " dBm");
	} else {
		sb_chr(&b, '-');
	}
	row(&y, TR(M17H_HOME_RSSI, "RSSI"), buf, ui_col.fg);
	sb_init(&b, buf, sizeof buf);
	if (v->battery_mv != 0) {
		sb_u32(&b, v->battery_mv / 1000u, 1);
		sb_chr(&b, '.');
		sb_u32(&b, (v->battery_mv % 1000u) / 10u, 2);
		sb_str(&b, " V  ");
	}
	sb_u32(&b, s->battery_pct, 1);		// the UI's smoothed reading, as the status strip shows it
	sb_chr(&b, '%');
	row(&y, TR(M17H_HOME_BATT, "Battery"), buf, ui_col.fg);
	const char *tw = tx_word(h);
	row(&y, TR(M17H_HOME_TX, "TX"), tw != NULL ? tw : TR(M17H_HOME_TX_LOCAL, "Local PTT"), tw ? ui_col.warn : ui_col.fg);
	row(&y, TR(M17H_HOME_HOST, "Host"), h->host ? (h->remote_tx ? TR(M17H_HOME_HOST_RTX, "Linked, Remote TX on") :
		TR(M17H_HOME_HOST_ON, "Linked")) : TR(M17H_HOME_HOST_OFF, "Not linked"), ui_col.fg);
	sb_init(&b, buf, sizeof buf);
	if (h->unread < 0) {
		sb_chr(&b, '-');
	} else {
		sb_u32(&b, (uint32_t)h->unread, 1);
		sb_str(&b, TR(M17H_HOME_NEW_OF, " new of "));
		sb_u32(&b, (uint32_t)h->inbox, 1);
	}
	row(&y, TR(M17H_HOME_MSGS, "Messages"), buf, h->unread > 0 ? ui_col.rx : ui_col.fg);
	sb_init(&b, buf, sizeof buf);
	if (h->heard[0]) {
		sb_str(&b, h->heard);
		sb_chr(&b, ' ');
		sb_age_long(&b, h->heard_age_ms);
	} else {
		sb_chr(&b, '-');
	}
	row(&y, TR(M17H_HOME_HEARD, "Heard"), buf, ui_col.fg);
	// The link quality score comes from Session 2's metrics (docs/coordination/SESSION3_REQUESTS.md): not yet there
	row(&y, TR(M17H_HOME_LINK, "Link"), TR(M17H_HOME_LINK_NA, "Unavailable"), ui_col.dim);
}

#endif

// ---------------------------------------------------------------- C: balanced
#if CONFIG_M17LINK_HOME == 3
static int chip(int x, int y, const char *s, color_t fg, color_t bg)
{
	const font_t *f = ui_layout.tiny;
	return x + gfx_pill(f, x, y, f->h + 4, s, fg, bg) + 4;
}

static void draw_c(const radio_view_t *v, const ui_state_t *s, const home_info_t *h)
{
	const ui_layout_t *L = &ui_layout;
	int w = gfx_width(), y = L->strip_h + 2;
	char buf[48], fit[40];
	sbuf_t b;
	// zone line, dim, with the position
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, v->vfo ? "VFO" : v->zone_name);
	gfx_text_fit(L->small, buf, w - 6 * L->small->w, fit, sizeof fit);
	gfx_text(L->small, 0, y, fit, ui_col.dim);
	if (!v->vfo) {
		sb_init(&b, buf, sizeof buf);
		sb_u32(&b, v->zone_pos + 1u, 1);
		sb_chr(&b, '/');
		sb_u32(&b, v->zone_size, 1);
		gfx_text(L->small, w - gfx_text_width(L->small, buf), y, buf, ui_col.dim);
	}
	y += L->small->h + 2;
	// the channel, large
	gfx_text_fit(L->large, v->ch.name, w, fit, sizeof fit);
	gfx_text(L->large, 0, y, fit, ui_col.fg);
	y += L->large->h;
	// the frequency
	freq_text(v, buf, sizeof buf);
	gfx_text(L->medium, 0, y, buf, ui_col.fg);
	y += L->medium->h + 4;
	// mode chips: the mode, M17's voice mode, the host link, and a warning when TX is not the normal local PTT
	int x = chip(0, y, h->mode, ui_col.pill_fg, ui_col.idle);
	if (h->codec[0])
		x = chip(x, y, h->codec, ui_col.fg, ui_col.line);
	if (h->host)
		x = chip(x, y, TR(M17H_HOME_PC, "PC"), ui_col.fg, ui_col.line);
	const char *tw = tx_word(h);
	if (tw != NULL) {
		y += L->tiny->h + 8;
		chip(0, y, tw, ui_col.pill_fg, ui_col.warn);
	}
	(void)x;
	y += L->tiny->h + 10;
	gfx_hline(0, y, w, ui_col.line);
	y += 6;
	// last heard
	gfx_text(L->tiny, 0, y, TR(M17H_HOME_LAST, "Last heard"), ui_col.dim);
	y += L->tiny->h;
	sb_init(&b, buf, sizeof buf);
	if (h->heard[0]) {
		sb_str(&b, h->heard);
		sb_str(&b, ", ");
		sb_age_long(&b, h->heard_age_ms);
	} else {
		sb_str(&b, TR(M17H_HOME_NOBODY, "Nobody yet"));
	}
	gfx_text_fit(L->small, buf, w, fit, sizeof fit);
	gfx_text(L->small, 0, y, fit, h->heard[0] ? ui_col.fg : ui_col.dim);
	y += L->small->h + 6;
	// messages
	if (h->unread >= 0) {
		gfx_text(L->tiny, 0, y, TR(M17H_HOME_MSGS, "Messages"), ui_col.dim);
		y += L->tiny->h;
		sb_init(&b, buf, sizeof buf);
		if (h->unread > 0) {
			sb_u32(&b, (uint32_t)h->unread, 1);
			sb_str(&b, h->unread == 1 ? TR(M17H_HOME_NEW1, " new message") : TR(M17H_HOME_NEWN, " new messages"));
		} else {
			sb_str(&b, TR(M17H_HOME_NONEW, "No new messages"));
		}
		gfx_text(L->small, 0, y, buf, h->unread > 0 ? ui_col.rx : ui_col.dim);
	}
	(void)s;
}

#endif

// ---------------------------------------------------------------- D: communication first (and E, its refinement)
#if CONFIG_M17LINK_HOME >= 4
#if CONFIG_M17LINK_HEBREW
#include "m17h_text.h"
#endif

static int chip_d(int x, int y, const char *s, color_t fg, color_t bg)
{
	const font_t *f = ui_layout.small;
	if (x + gfx_text_width(f, s) + 8 > gfx_width())
		return x;		// no room: left out rather than cut
	return x + gfx_pill(f, x, y, f->h + 4, s, fg, bg) + 4;
}

// One line of text, reordered for display by the bidi layer: a line whose first letter is Hebrew is a right-to-left
// paragraph, drawn from the right (a message's text, and in design E its own lines in a Hebrew UI)
static void line_at(const font_t *f, const char *text, int y, color_t c)
{
	int w = gfx_width();
	char fit[48], line[48];
#if CONFIG_M17LINK_HEBREW
	m17h_mixed_to_display(text, fit, (size_t)(w / f->w) * 2u + 1u < sizeof fit ? (size_t)(w / f->w) * 2u + 1u : sizeof fit);
#else
	m17l_utf8_to_display(text, fit, sizeof fit);
#endif
	gfx_text_fit(f, fit, w, line, sizeof line);
#if CONFIG_M17LINK_HEBREW
	if (m17h_disp_level(line))
		gfx_text(f, w - gfx_text_width(f, line), y, line, c);
	else
#endif
		gfx_text(f, 0, y, line, c);
}

#if CONFIG_M17LINK_HOME == 5
// A label and a measured value ("-85 dBm"). In a right-to-left label the bidi algorithm would put a value's minus
// sign after its digits ("85-"): the value is drawn on its own, left to right, beside the label
static void value_line(const font_t *f, const char *label, const char *value, int y, color_t c)
{
#if CONFIG_M17LINK_HEBREW
	char disp[48];
	m17h_mixed_to_display(label, disp, sizeof disp);
	if (m17h_disp_level(disp)) {
		int w = gfx_width(), lw = gfx_text_width(f, disp), vw = gfx_text_width(f, value);
		if (lw + f->w + vw <= w) {
			gfx_text(f, w - lw, y, disp, c);
			gfx_text(f, w - lw - f->w - vw, y, value, c);
			return;
		}
	}
#endif
	char buf[64];
	sbuf_t b;
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, label);
	sb_str(&b, value);
	line_at(f, buf, y, c);
}
#endif

static void text_line(const char *text, int y)
{
	line_at(ui_layout.small, text, y, ui_col.fg);
}

#if CONFIG_M17LINK_HOME == 5
const char *ui_m17a_msg_status(const m17l_msg_t *m);	// core/m17link/m17link_ui.c

// My newest message to a station, when it is newer than the last one in: to whom and when, the text, then what is
// known about it in the words of Sent ("delivered" only on the station's receipt)
static int draw_mine(const home_info_t *h, int y)
{
	const ui_layout_t *L = &ui_layout;
	char buf[48], call[12];
	sbuf_t b;
	m17l_addr_text(h->mine->peer, call);
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, TR(M17H_HOME_ME_TO, "Me to "));
	sb_str(&b, call);
	sb_str(&b, ", ");
	sb_age_long(&b, h->mine_age_ms);
	line_at(L->tiny, buf, y, ui_col.dim);
	y += L->tiny->h;
	text_line(h->mine->text, y);
	y += L->small->h + 1;
	color_t c = h->mine->state == M17L_MSG_DELIVERED ? ui_col.rx : h->mine->state == M17L_MSG_FAILED ? ui_col.warn :
		ui_col.dim;
	line_at(L->tiny, ui_m17a_msg_status(h->mine), y, c);
	return y + L->tiny->h + 4;
}

// The heard station's average signal as this radio measured it over its transmissions, with how long ago it was
// last heard. Nothing measured (no M17 link quality in this build, or none for it): no line
static int draw_heard_lq(const home_info_t *h, int y)
{
#if CONFIG_M17LINK_LINKQ
	ui_linkq_t q;
	if (h->heard_addr == 0 || !ui_svc_m17_linkq(h->heard_addr, &q) || !(q.valid & UI_LQ_RSSI_AVG))
		return y;
	const ui_layout_t *L = &ui_layout;
	char buf[48];
	sbuf_t b;
	char val[16];
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, TR(M17H_HOME_AVG_FROM, "Average from "));
	sb_str(&b, h->heard);
	sb_str(&b, ": ");
	sb_init(&b, val, sizeof val);
	sb_i32(&b, q.rssi_avg_dbm);
	sb_str(&b, " dBm");
	value_line(L->tiny, buf, val, y, ui_col.dim);
	return y + L->tiny->h + 1;
#else
	(void)h;
	return y;
#endif
}
#endif

static void draw_d(const radio_view_t *v, const ui_state_t *s, const home_info_t *h)
{
	const ui_layout_t *L = &ui_layout;
	int w = gfx_width(), y = L->strip_h + 2;
	char buf[48], fit[48];
	sbuf_t b;
	// zone and position, small and dim: where the channel knob is
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, v->vfo ? "VFO" : v->zone_name);
	gfx_text_fit(L->tiny, buf, w - 6 * L->tiny->w, fit, sizeof fit);
	gfx_text(L->tiny, 0, y, fit, ui_col.dim);
	if (!v->vfo) {
		sb_init(&b, buf, sizeof buf);
		sb_u32(&b, v->zone_pos + 1u, 1);
		sb_chr(&b, '/');
		sb_u32(&b, v->zone_size, 1);
		gfx_text(L->tiny, w - gfx_text_width(L->tiny, buf), y, buf, ui_col.dim);
	}
	y += L->tiny->h + 2;
	// the frequency, the largest thing on the screen, then the channel's name
	sb_init(&b, buf, sizeof buf);
	sb_freq(&b, v->ch.rx_hz);
	int fw = gfx_text_width(L->large, buf);
	gfx_text(L->large, 0, y, buf, ui_col.fg);
	gfx_text(L->tiny, fw + 4, y + L->large->h - L->tiny->h - 2, "MHz", ui_col.dim);
	y += L->large->h + 2;
	gfx_text_fit(L->medium, v->ch.name, w, fit, sizeof fit);
	gfx_text(L->medium, 0, y, fit, ui_col.fg);
	y += L->medium->h + 4;
	// state chips: mode, M17 voice mode, the computer link, and what is not the normal local PTT
	int x = chip_d(0, y, h->mode, ui_col.pill_fg, ui_col.idle);
	if (h->codec[0])
		x = chip_d(x, y, h->vd1600 ? TR(M17H_HOME_VD1600_SHORT, "V+D 1600") : TR(M17H_HOME_V3200_SHORT, "V 3200"),
			ui_col.fg, ui_col.line);
	if (h->host)
		x = chip_d(x, y, TR(M17H_HOME_PC, "PC"), ui_col.fg, ui_col.line);
	const char *tw = tx_word(h);
	if (tw != NULL)
		x = chip_d(x, y, tw, ui_col.pill_fg, ui_col.warn);
	(void)x;
	y += L->small->h + 10;
	// the messages panel
	gfx_hline(0, y, w, ui_col.line);
	y += 4;
	if (h->unread >= 0) {
		sb_init(&b, buf, sizeof buf);
		sb_u32(&b, (uint32_t)h->unread, 1);
		int bw = h->unread > 0 ? gfx_pill(L->medium, 0, y, L->medium->h + 2, buf, ui_col.pill_fg, ui_col.rx) + 6 : 0;
		sb_init(&b, buf, sizeof buf);
		if (h->unread > 0)
			sb_str(&b, h->unread == 1 ? TR(M17H_HOME_NEW1_D, "new message") : TR(M17H_HOME_NEWN_D, "new messages"));
		else
			sb_str(&b, TR(M17H_HOME_NONEW, "No new messages"));
		gfx_text(L->small, bw, y + (L->medium->h + 2 - L->small->h) / 2, buf, h->unread > 0 ? ui_col.rx : ui_col.dim);
		y += L->medium->h + 6;
#if CONFIG_M17LINK_HOME == 5
		if (h->mine != NULL && (h->last == NULL || (int32_t)(h->mine->at_ms - h->last->at_ms) > 0)) {
			y = draw_mine(h, y);
		} else
#endif
		if (h->last != NULL) {
			// who and when, then the text itself (Hebrew drawn right to left by the text layer)
			char call[12];
			m17l_addr_text(h->last->peer, call);
			sb_init(&b, buf, sizeof buf);
			sb_str(&b, call);
			sb_str(&b, ", ");
			sb_age_long(&b, h->last_age_ms);
#if CONFIG_M17LINK_HOME == 5
			line_at(L->tiny, buf, y, ui_col.dim);
#else
			gfx_text(L->tiny, 0, y, buf, ui_col.dim);
#endif
			y += L->tiny->h;
			text_line(h->last->text, y);
			y += L->small->h + 4;
		}
	}
	// the last station heard
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, TR(M17H_HOME_HEARD_D, "Heard "));
	if (h->heard[0]) {
		sb_str(&b, h->heard);
		sb_str(&b, ", ");
		sb_age_long(&b, h->heard_age_ms);
	} else {
		sb_chr(&b, '-');
	}
#if CONFIG_M17LINK_HOME == 5
	line_at(L->small, buf, y, h->heard[0] ? ui_col.fg : ui_col.dim);
#else
	gfx_text_fit(L->small, buf, w, fit, sizeof fit);
	gfx_text(L->small, 0, y, fit, h->heard[0] ? ui_col.fg : ui_col.dim);
#endif
	y += L->small->h + 2;
#if CONFIG_M17LINK_HOME == 5
	y = draw_heard_lq(h, y);
	// the signal on this channel now, labeled so: never read as the heard station's
	sb_init(&b, fit, sizeof fit);
	if (v->rssi_dbm != 0) {
		sb_i32(&b, v->rssi_dbm);
		sb_str(&b, " dBm");
	} else {
		sb_chr(&b, '-');
	}
	value_line(L->tiny, TR(M17H_HOME_SIGNAL_NOW, "Signal now "), fit, y, ui_col.dim);
	(void)s;
}
#else
	// signal and link quality: the radio's reading, or a plain "not reported"; never a guess or a distance
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, TR(M17H_HOME_SIGNAL_D, "Signal "));
	if (v->rssi_dbm != 0) {
		sb_i32(&b, v->rssi_dbm);
		sb_str(&b, " dBm");
	} else {
		sb_chr(&b, '-');
	}
	sb_str(&b, TR(M17H_HOME_LINKQ_D, "  Link "));
	sb_str(&b, TR(M17H_HOME_LINK_NR, "not reported"));
	gfx_text_fit(L->tiny, buf, w, fit, sizeof fit);
	gfx_text(L->tiny, 0, y, fit, ui_col.dim);
	(void)s;
}
#endif
#endif

bool m17l_home_draw(const radio_view_t *v, const ui_state_t *s)
{
	if (v->state != RS_IDLE || v->monitor || v->scan != 0 || v->hotspot)
		return false;	// RadioFoundry's screens for everything but the quiet idle channel
	home_info_t h;
	gather(v, &h);
#if CONFIG_M17LINK_HOME == 1
	draw_a(v, s, &h);
#elif CONFIG_M17LINK_HOME == 2
	draw_b(v, s, &h);
#elif CONFIG_M17LINK_HOME >= 4
	draw_d(v, s, &h);
#else
	draw_c(v, s, &h);
#endif
	return true;
}
#endif
