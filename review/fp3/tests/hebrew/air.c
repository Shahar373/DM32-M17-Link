/* SPDX-License-Identifier: MIT */
/* What a canned reply of the Hebrew catalog becomes on air: the radio's own conversion functions. argv: UTF-8 texts */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "m17/m17_text.h"
#include "ui/m17h_text.h"

int main(int argc, char **argv)
{
	for (int i = 1; i < argc; i++) {
		char d[128], sent[256], good[256];
		size_t n = 0;
		const char *s = argv[i];
		while (*s) {			/* the catalog's encoding: tools/i18n.py */
			int k;
			uint32_t cp = m17h_disp_next(s, &k);
#if CONFIG_M17LINK_HE_COMPACT
			int hit = 0;
			for (unsigned b = M17H_COMPACT_FIRST; b <= M17H_COMPACT_LAST && !hit; b++) {
				char one[2] = { (char)b, 0 };
				int j;
				if (m17h_disp_next(one, &j) == cp) { d[n++] = (char)b; hit = 1; }
			}
			if (hit) { s += k; continue; }
#endif
			(void)cp;
			memcpy(d + n, s, (size_t)k);
			n += (size_t)k;
			s += k;
		}
		d[n] = 0;
		size_t a = m17_text_from_display(d, sent, sizeof sent);
		size_t b = m17h_display_to_utf8(d, good, sizeof good);
		printf("%s\t%s\n", a ? sent : "", b ? good : "");
	}
}
