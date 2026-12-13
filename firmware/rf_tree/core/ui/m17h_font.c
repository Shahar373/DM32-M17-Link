// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Lookup in the M17Link Hebrew bitmap face (m17h_font.h). The glyph data in m17h_font_data.inc is OFL-1.1; this file
// is the search. Flash only: no RAM.
#include "config.h"

#if CONFIG_M17LINK_HEBREW
#include <stddef.h>
#include "m17h_font.h"

typedef struct {
	uint8_t w, h;
	const uint8_t *bits;
	const uint16_t *index;
} m17h_face_t;

#include "m17h_font_data.inc"

const uint8_t *m17h_glyph(const font_t *f, uint32_t cp, int *top, int *rows)
{
	const m17h_face_t *face = NULL;
	for (size_t i = 0; i < sizeof m17h_faces / sizeof m17h_faces[0]; i++)
		if (m17h_faces[i].w == f->w && m17h_faces[i].h == f->h)
			face = &m17h_faces[i];
	if (face == NULL || cp > 0xFFFFu)
		return NULL;
	size_t lo = 0, hi = sizeof m17h_font_cp / sizeof m17h_font_cp[0];
	while (lo < hi) {
		size_t mid = (lo + hi) / 2;
		if (m17h_font_cp[mid] == cp) {
			const uint8_t *g = face->bits + face->index[mid];
			*top = g[0];
			*rows = g[1];
			return g + 2;
		}
		if (m17h_font_cp[mid] < cp)
			lo = mid + 1;
		else
			hi = mid;
	}
	return NULL;
}
#endif
