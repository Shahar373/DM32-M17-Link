// SPDX-License-Identifier: MIT
// DM32-M17-Link LRD laboratory: the mark on the display (lrdmark.h)
#include "config.h"
#if CONFIG_M17LINK_LRD_LAB
#include "lab/lrdmark.h"
#include "ui/gfx.h"

void lrdmark_draw(void)
{
	int w = gfx_width(), y = gfx_height() - LRDMARK_ROWS;

	gfx_clip_off();
	gfx_fill(0, y, w, LRDMARK_ROWS, LRDMARK_RED);
	gfx_text(&font_8x16, (w - gfx_text_width(&font_8x16, LRDMARK_TEXT)) / 2, y + 1, LRDMARK_TEXT, LRDMARK_WHITE);
}
#endif
