/* SPDX-License-Identifier: MIT */
/* Host test double of dl_fmt (see debuglink/dl_fmt.h) */
#include <stdio.h>
#include "debuglink/dl_fmt.h"
size_t dl_vfmt(char *buf, size_t cap, const char *fmt, va_list ap)
{
	if (cap == 0)
		return 0;
	int n = vsnprintf(buf, cap, fmt, ap);
	if (n < 0) { buf[0] = 0; return 0; }
	return (size_t)n < cap ? (size_t)n : cap - 1;
}
void dl_text_init(dl_text_t *t, char *buf, size_t cap) { t->buf = buf; t->cap = cap; t->len = 0; t->full = false; }
void dl_text(dl_text_t *t, const char *fmt, ...)
{
	char tmp[256];
	va_list ap;
	va_start(ap, fmt);
	int n = vsnprintf(tmp, sizeof tmp, fmt, ap);
	va_end(ap);
	if (n < 0 || (size_t)n >= sizeof tmp || t->len + (size_t)n > t->cap) { t->full = true; return; }
	for (int i = 0; i < n; i++) t->buf[t->len + i] = tmp[i];
	t->len += (size_t)n;
}
