// SPDX-License-Identifier: MIT
// The mark on the display (src/lab/lrdmark.c), drawn by the firmware's own drawing code into a frame as large as the
// DM-32UV's. HOST. Writes the frame as a PPM picture when a name is given
#include <stdio.h>
#include <string.h>
#include "lab/lrdmark.h"
#include "ui/gfx.h"

static void d_init(void) {}
static void d_light(uint8_t p) { (void)p; }
static void d_flush(const void *fb, const uint16_t *pal, uint16_t y0, uint16_t y1) { (void)fb; (void)pal; (void)y0; (void)y1; }

int main(int argc, char **argv)
{
	static const hal_display_t disp = { .width = 240, .height = 320, .bpp = 4, .init = d_init, .flush_indexed = d_flush, .set_backlight = d_light };
	const color_t bg = RGB565(0, 0, 0);
	int red = 0, white = 0, above = 0, edge = 0;

	if (!gfx_init(&disp)) {
		return puts("mark_test: no display"), 1;
	}
	gfx_clear(bg);
	for (int i = 0; i < 20; i++) {	// a busy screen: more colors than the palette holds
		gfx_fill(0, i * 14, 240, 14, RGB565(0, i * 12, 255 - i * 12));
	}
	color_t before = gfx_get_pixel(5, 319 - LRDMARK_ROWS);
	gfx_clip(10, 10, 20, 20);	// what a screen left behind must not matter
	lrdmark_draw();
	for (int y = 320 - LRDMARK_ROWS; y < 320; y++) {
		for (int x = 0; x < 240; x++) {
			color_t c = gfx_get_pixel(x, y);
			int r = c >> 11, g = c >> 5 & 63, b = c & 31;
			bool w = r > 24 && g > 48 && b > 24;
			white += w;
			red += r > 20 && g < 16 && b < 8;
			edge += w && (x < 4 || x > 235);
		}
	}
	above = gfx_get_pixel(5, 319 - LRDMARK_ROWS) == before;
	if (argc > 1) {
		FILE *f = fopen(argv[1], "wb");
		fprintf(f, "P6 240 320 255\n");
		for (int i = 0; i < 240 * 320; i++) {
			color_t c = gfx_get_pixel(i % 240, i / 240);
			fputc((c >> 11) << 3, f); fputc((c >> 5 & 63) << 2, f); fputc((c & 31) << 3, f);
		}
		fclose(f);
	}
	bool ok = red + white == 240 * LRDMARK_ROWS && white > 300 && !edge && above;
	printf("mark_test: red %d, white %d, %s\n", red, white, ok ? "passed" : "FAILED");
	return !ok;
}
