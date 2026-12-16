// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// M17Link Preview start-up screen (Phase 25B, overlay 1200, CONFIG_M17LINK_BOOT; docs/phase25b/BOOT_SCREEN.md).
//
//   CONFIG_M17LINK_BOOT=1  A  wordmark: "M17LINK", a short rule, "Preview 1", the base firmware's version small
//   CONFIG_M17LINK_BOOT=2  B  radio symbol: a mast with two pairs of waves, the wordmark under it
//   CONFIG_M17LINK_BOOT=3  C  technical: the wordmark and a key/value table (firmware, base, build, voice, board)
//   CONFIG_M17LINK_BOOT_ART=y  the owner's artwork (core/ui/m17l_boot_art.inc, made by tools/radio_ui/boot_logo.py
//                              -o .../m17l_boot_art.inc) centered above the wordmark, in place of A's or B's mark
//
// Drawn with the display's primitives and the radio's own fonts: no bitmap in the default designs, no frame buffer, no
// heap, a few dozen bytes of stack. Nothing waits: RadioFoundry decides how long its start-up screen stays, as before,
// and the screen is drawn where m17l_splash_draw was drawn (overlay 0203). It shows no private data: neither the
// owner's boot lines nor a callsign. Only the version, which the About page shows as well, and the radio's model.
// Off (0), the start-up screen is the one CONFIG_M17LINK_SPLASH(_MIN) selects, byte for byte as before.
#include "config.h"

#if CONFIG_M17LINK_SPLASH && CONFIG_M17LINK_BOOT
#include <stdint.h>
#include "ui_screens.h"
#include "gfx.h"
#include "fmt.h"
#include "m17l_boot.h"
#if CONFIG_M17LINK_BOOT_ART
#if defined(__has_include)
#if !__has_include("m17l_boot_art.inc")
#error "CONFIG_M17LINK_BOOT_ART=y needs core/ui/m17l_boot_art.inc (tools/radio_ui/boot_logo.py PNG -o ...)"
#endif
#endif
#include "m17l_boot_art.inc"	// M17L_LOGO_W, M17L_LOGO_H, m17l_logo_pal, m17l_logo_rle (boot_logo.py's format)
#endif

// The release this screen names. A build may set it (-DM17L_BOOT_RELEASE=...); never a callsign or a name
#ifndef M17L_BOOT_RELEASE
#define M17L_BOOT_RELEASE	"Preview 1"
#endif

// Fixed colors: the screen is drawn before the theme matters, on black, as the minimal screen (overlay 0303)
#define BOOT_BG		RGB565(0, 0, 0)
#define BOOT_FG		RGB565(236, 238, 242)
#define BOOT_DIM	RGB565(150, 154, 160)
#define BOOT_ACCENT	RGB565(30, 98, 214)

static bool mono(void) { return gfx_bpp() == 1; }
static color_t fg(void) { return mono() ? ui_col.fg : BOOT_FG; }
static color_t dim(void) { return mono() ? ui_col.fg : BOOT_DIM; }
static color_t accent(void) { return mono() ? ui_col.fg : BOOT_ACCENT; }

static void center(const font_t *f, int y, const char *s, color_t c)
{
	gfx_text(f, (gfx_width() - gfx_text_width(f, s)) / 2, y, s, c);
}

// The wordmark: "M17" in the accent color, "LINK" in the text color, the largest font that fits. Returns its bottom
static int wordmark(int y)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = gfx_text_width(L->large, "M17LINK") <= gfx_width() - 8 ? L->large : L->medium;
	int w1 = gfx_text_width(f, "M17"), ww = w1 + gfx_text_width(f, "LINK");
	int x = (gfx_width() - ww) / 2;
	gfx_text(f, x, y, "M17", accent());
	gfx_text(f, x + w1, y, "LINK", fg());
	return y + f->h;
}

// The base firmware and its version along the bottom (the About page has the full credits); the version alone when
// the line does not fit
static void footer(const char *version)
{
	const font_t *f = ui_layout.tiny;
	char foot[48];
	sbuf_t b;
	sb_init(&b, foot, sizeof foot);
	sb_str(&b, "RadioFoundry ");
	sb_str(&b, version != NULL ? version : "");
	if (gfx_text_width(f, foot) > gfx_width() - 4) {
		sb_init(&b, foot, sizeof foot);
		sb_str(&b, version != NULL ? version : "");
	}
	int bottom = gfx_height() >= 200 ? 10 : 2;
	center(f, gfx_height() - bottom - f->h, foot, dim());
}

#if CONFIG_M17LINK_BOOT_ART
// The owner's artwork, as boot_logo.py encodes it: a byte is a run, bits 7-6 the color (0 transparent), 5-0 the run
// length less one. Drawn pixel by pixel from flash: nothing is unpacked into RAM
static void art(int x, int y)
{
	int px = 0, py = 0;
	for (unsigned i = 0; i < sizeof m17l_logo_rle; i++) {
		uint8_t b = m17l_logo_rle[i];
		unsigned c = b >> 6, n = (b & 63u) + 1u;
		for (unsigned j = 0; j < n; j++) {
			if (c != 0)
				gfx_pixel(x + px, y + py, mono() ? (c == 1 ? ui_col.fg : ui_col.bg) : (color_t)m17l_logo_pal[c]);
			if (++px == M17L_LOGO_W) {
				px = 0;
				py++;
			}
		}
	}
}
#define MARK_H	M17L_LOGO_H
static void mark(int cx, int y) { art(cx - M17L_LOGO_W / 2, y); }
#elif CONFIG_M17LINK_BOOT == 2
// Concept B: a mast and two pairs of waves, drawn from lines and points (no bitmap). The waves are quarter-circle
// arcs to each side of the mast's top, radius 14 and 24, two pixels thick
#define MARK_H	56
static void arc_pair(int cx, int cy, int r, color_t c)
{
	// the points of a circle of radius r whose angle from the horizontal is under 50 degrees, each side
	int x = r, y = 0, err = 1 - r;
	while (x >= y) {
		if (y * 6 <= x * 7) {	// tan 50 = 1.19
			for (int t = 0; t < 2; t++) {
				gfx_pixel(cx + x - t, cy - y, c);
				gfx_pixel(cx + x - t, cy + y, c);
				gfx_pixel(cx - x + t, cy - y, c);
				gfx_pixel(cx - x + t, cy + y, c);
			}
		}
		y++;
		if (err < 0) {
			err += 2 * y + 1;
		} else {
			x--;
			err += 2 * (y - x) + 1;
		}
	}
}
static void mark(int cx, int y)
{
	int top = y + 22;
	gfx_fill(cx - 1, top, 3, MARK_H - 22, fg());		// the mast
	gfx_fill(cx - 8, y + MARK_H - 3, 17, 3, fg());		// its foot
	gfx_fill(cx - 3, top - 3, 7, 7, accent());		// the radiator
	arc_pair(cx, top, 14, accent());
	arc_pair(cx, top, 24, dim());
}
#endif

void m17l_boot_draw(const char *board_name, const char *version)
{
	const ui_layout_t *L = &ui_layout;
	int w = gfx_width(), h = gfx_height();
	gfx_clear(mono() ? ui_col.bg : BOOT_BG);
#if CONFIG_M17LINK_BOOT == 3 && !CONFIG_M17LINK_BOOT_ART
	// Concept C: technical. The wordmark at the top left side, a rule, then what this image is. Nothing measured,
	// nothing private: the model, the release, the base version and the build's fixed parts
	const font_t *kf = L->small;
	int y = h >= 200 ? h / 6 : 2;
	y = wordmark(y) + 4;
	gfx_hline(w / 8, y, w - w / 4, accent());
	y += 10;
	static const char *const keys[] = { "Firmware", "Base", "Build", "Codec 2", "Radio" };
	// the build line from the switches this image was built with, not a fixed text
	char build[24];
	sbuf_t b;
	sb_init(&b, build, sizeof build);
	sb_str(&b, CONFIG_M17LINK_HOME == 6 ? "E.3" : "Home");
	if (CONFIG_M17LINK_MSG_V2)
		sb_str(&b, " Chats");
	if (CONFIG_M17LINK_HEBREW)
		sb_str(&b, " HE");
	const char *vals[5] = { M17L_BOOT_RELEASE, version != NULL ? version : "-", build,
		CONFIG_M17LINK_C2_1600 ? "3200, 1600" : "3200", board_name != NULL ? board_name : "-" };
	int kx = w / 12, vx = kx + gfx_text_width(kf, "Firmware") + kf->w * 2;
	for (int i = 0; i < 5 && y + kf->h <= h - ui_layout.tiny->h - 12; i++) {
		char out[32];
		gfx_text(kf, kx, y, keys[i], dim());
		gfx_text_fit(kf, vals[i], w - vx - 2, out, sizeof out);
		gfx_text(kf, vx, y, out, fg());
		y += kf->h + 4;
	}
	(void)footer;
#else
	// Concepts A and B, and the owner's artwork: centered both ways, the mark (if any) above the wordmark
	int mh = 0;
#if CONFIG_M17LINK_BOOT_ART || CONFIG_M17LINK_BOOT == 2
	bool room = h >= MARK_H + L->large->h + L->small->h + 60 && w >= 64;
	if (room)
		mh = MARK_H + 14;
#endif
	int block = mh + L->large->h + 10 + L->small->h;
	int y = (h - block) / 2 - (h >= 200 ? 12 : 0);
	if (y < 0)
		y = 0;
#if CONFIG_M17LINK_BOOT_ART || CONFIG_M17LINK_BOOT == 2
	if (mh)
		mark(w / 2, y);
#endif
	y = wordmark(y + mh);
	gfx_hline(w / 2 - w / 10, y + 4, w / 5, accent());
	center(L->small, y + 10, M17L_BOOT_RELEASE, dim());
	footer(version);
	(void)board_name;
#endif
}
#endif
