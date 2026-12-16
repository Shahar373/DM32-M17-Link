// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link start-up screen (Session 3, overlay 0203): see m17l_splash.h. The logo is a placeholder until the
// project has its own (docs/architecture/BOOT_LOGO.md); replace core/ui/m17l_logo_data.inc with boot_logo.py
#include "config.h"

#if CONFIG_M17LINK_SPLASH && CONFIG_M17LINK_BOOT
// Phase 25B (overlay 1200): the Preview start-up screen (core/ui/m17l_boot.c) in place of the screens below, which are
// then not linked (nor their logo bitmaps)
#include "m17l_splash.h"
#include "m17l_boot.h"

void m17l_splash_draw(const char *board_name, const char *version, const char *line1, const char *line2)
{
	(void)line1;	// the owner's boot lines are private by default: the Preview screen does not show them
	(void)line2;
	m17l_boot_draw(board_name, version);
}
#elif CONFIG_M17LINK_SPLASH
#include <stdint.h>
#include "ui_screens.h"
#include "gfx.h"
#include "fmt.h"
#include "i18n.h"
#include "m17l_splash.h"
#if CONFIG_M17LINK_SPLASH_MIN
// The minimal screen (Phase 11) links one badge bitmap, edge to edge, chosen by CONFIG_M17LINK_SPLASH_LOGO
#if CONFIG_M17LINK_SPLASH_LOGO == 112
#include "m17l_logo_badge112.inc"
#elif CONFIG_M17LINK_SPLASH_LOGO == 96
#include "m17l_logo_badge96.inc"
#else
#include "m17l_logo_badge84.inc"
#endif
#else
#include "m17l_logo_data.inc"
#endif

#if !CONFIG_M17LINK_SPLASH_MIN
static const color_t M17_BLUE = RGB565(30, 98, 214);
#endif

// The logo at scale k (1 or 2), its top left at x, y. A 1 bpp panel draws the first color as ink, the others as paper
static void draw_logo(int x, int y, int k)
{
	bool mono = gfx_bpp() == 1;
	int px = 0, py = 0;
	for (unsigned i = 0; i < sizeof m17l_logo_rle; i++) {
		uint8_t b = m17l_logo_rle[i];
		unsigned c = b >> 6, n = (b & 63u) + 1u;
		for (unsigned j = 0; j < n; j++) {
			if (c != 0) {
				color_t col = mono ? (c == 1 ? ui_col.fg : ui_col.bg) : (color_t)m17l_logo_pal[c];
				for (int dy = 0; dy < k; dy++)
					for (int dx = 0; dx < k; dx++)
						gfx_pixel(x + px * k + dx, y + py * k + dy, col);
			}
			if (++px == M17L_LOGO_W) {
				px = 0;
				py++;
			}
		}
	}
}

#if CONFIG_M17LINK_SPLASH_MIN
// The signature under the logo: a name, not translated text
#ifndef M17L_SPLASH_SIGNATURE
#define M17L_SPLASH_SIGNATURE	"shahar"
#endif

// Phase 11 minimal screen (docs/phase11/BOOT_SPLASH.md): black, the badge centered both ways, and the signature small
// and light gray near the bottom. Nothing else: no name, no owner lines, no version. The owner's lines stay in the
// codeplug, and the credits and the version stay on the About page. A panel too small for the badge shows the
// signature alone
void m17l_splash_draw(const char *board_name, const char *version, const char *line1, const char *line2)
{
	(void)board_name;
	(void)version;
	(void)line1;
	(void)line2;
	int w = gfx_width(), h = gfx_height();
	bool mono = gfx_bpp() == 1;
	color_t bg = mono ? ui_col.bg : RGB565(0, 0, 0);
	gfx_clear(bg);
	const font_t *f = ui_layout.tiny;
	int bottom = h >= 200 ? 10 : h >= 100 ? 5 : 2;	// the font cell's bottom above the screen's: the letters end 13 px up
	int sig_y = h - bottom - f->h;
	if (sig_y - 2 >= M17L_LOGO_H && w >= M17L_LOGO_W) {
		int y = (h - M17L_LOGO_H) / 2;
		if (y + M17L_LOGO_H > sig_y - 2)	// never over the signature
			y = sig_y - 2 - M17L_LOGO_H;
		draw_logo((w - M17L_LOGO_W) / 2, y, 1);
	}
	const char *sig = M17L_SPLASH_SIGNATURE;
	gfx_text(f, (w - gfx_text_width(f, sig)) / 2, sig_y, sig, mono ? ui_col.fg : RGB565(176, 176, 176));
}
#else
void m17l_splash_draw(const char *board_name, const char *version, const char *line1, const char *line2)
{
	int w = gfx_width(), h = gfx_height();
	const ui_layout_t *L = &ui_layout;
	gfx_clear(ui_col.bg);

	// The owner's lines, or the radio's name and what this firmware is for
	const char *lines[2] = { line1 != NULL ? line1 : "", line2 != NULL ? line2 : "" };
	if (lines[0][0] == '\0' && lines[1][0] == '\0') {
		lines[0] = board_name;
		lines[1] = TR(M17L_SPLASH_TAGLINE, "Digital Voice & Data");
	}
	const font_t *wf = gfx_text_width(L->large, "M17LINK") <= w - 4 ? L->large : L->medium;
	const font_t *lf = L->medium;
	for (int i = 0; i < 2; i++)
		if (gfx_text_width(lf, lines[i]) > w - 2)
			lf = L->small;
	int n_lines = (lines[0][0] != '\0') + (lines[1][0] != '\0');

	// Footer: the firmware this is built on, with its version (the About page has the full credits)
	const font_t *ff = L->tiny;
	char foot[48];
	sbuf_t b;
	sb_init(&b, foot, sizeof foot);
	sb_str(&b, "RadioFoundry ");
	sb_str(&b, version);
	if (gfx_text_width(ff, foot) > w) {
		sb_init(&b, foot, sizeof foot);
		sb_str(&b, version);
	}
	int foot_y = h - ff->h;

	int gap = h >= 200 ? 8 : h >= 100 ? 4 : 2;
	int text_h = wf->h + gap + (n_lines > 0 ? gap + n_lines * lf->h : 0);
	int avail = foot_y - 2 * gap - text_h;
	int k = avail >= 2 * M17L_LOGO_H + gap && w >= 2 * M17L_LOGO_W + 8 ? 2 : 1;
	bool logo = avail >= M17L_LOGO_H && w >= M17L_LOGO_W;	// a small panel shows the name alone
	int total = (logo ? k * M17L_LOGO_H + gap : 0) + text_h;
	int y = (foot_y - total) / 2;
	if (y < 0)
		y = 0;
	if (logo) {
		draw_logo((w - k * M17L_LOGO_W) / 2, y, k);
		y += k * M17L_LOGO_H + gap;
	}
	// The name: "M17" in the logo's blue, "LINK" in the text color
	int w1 = gfx_text_width(wf, "M17"), ww = w1 + gfx_text_width(wf, "LINK");
	int x = (w - ww) / 2;
	gfx_text(wf, x, y, "M17", gfx_bpp() == 1 ? ui_col.fg : M17_BLUE);
	gfx_text(wf, x + w1, y, "LINK", ui_col.fg);
	y += wf->h;
	gfx_hline(w / 2 - w / 6, y + gap / 2, w / 3, gfx_bpp() == 1 ? ui_col.fg : M17_BLUE);
	y += gap;
	if (n_lines > 0) {
		y += gap;
		for (int i = 0; i < 2; i++) {
			if (lines[i][0] == '\0')
				continue;
			gfx_text(lf, (w - gfx_text_width(lf, lines[i])) / 2, y, lines[i], ui_col.fg);
			y += lf->h;
		}
	}
	gfx_text(ff, (w - gfx_text_width(ff, foot)) / 2, foot_y, foot, ui_col.dim);
}
#endif	// CONFIG_M17LINK_SPLASH_MIN
#endif
