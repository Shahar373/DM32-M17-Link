/* SPDX-License-Identifier: MIT */
/* Host test double of RadioFoundry's core/debuglink/dl_fmt.h (the same API and the same "a piece fits whole or is
 * dropped" rule), so these tests run without the pinned RadioFoundry tree. The real dl_fmt.c is exercised by the
 * m17lDevDiagTest target in the RadioFoundry host suite (overlay 1400) */
#ifndef DL_FMT_H
#define DL_FMT_H
#include <stdarg.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
typedef struct { char *buf; size_t cap; size_t len; bool full; } dl_text_t;
size_t dl_vfmt(char *buf, size_t cap, const char *fmt, va_list ap);
void dl_text_init(dl_text_t *t, char *buf, size_t cap);
void dl_text(dl_text_t *t, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
#endif
