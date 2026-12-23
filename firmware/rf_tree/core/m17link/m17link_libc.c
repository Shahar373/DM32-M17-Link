// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Small replacements for two C library functions (CONFIG_M17LINK_SMALL_LIBC, docs/fp3/RESOURCE_STUDY.md). newlib's snprintf
// brings its floating-point formatter, arbitrary-precision arithmetic, malloc, stdio streams and signals: about 24 KB for
// text that holds only integers and strings. newlib's strstr is a 1.6 KB two-way search for menu lines of 40 characters.
// The linker takes these definitions before it looks into libc.a, so no caller changes.
//
// snprintf here knows %d %i %u %x %X %c %s %%, the flags '-' and '0', a width, a precision (digits, or '*') and the
// lengths h, hh, l, z. Anything else (%f, %lld, %p, ...) prints as "%?" and consumes nothing more, so a mistake shows and
// never reads the wrong argument size: tests/unit/test_m17link_libc.c checks this against the host's C library, and
// build_profiles.sh stops when any part of newlib's formatter comes back into the image.
#ifndef M17LINK_LIBC_HOST_TEST
#include "config.h"
#else
#define CONFIG_M17LINK_SMALL_LIBC 1
#define snprintf m17link_snprintf
#define strstr m17link_strstr
#endif

#if CONFIG_M17LINK_SMALL_LIBC
#include <stdarg.h>
#include <stdbool.h>
#include <stddef.h>

int snprintf(char *buf, size_t cap, const char *fmt, ...);
char *strstr(const char *hay, const char *needle);

typedef struct {
	char *buf;
	size_t cap;
	size_t n;	// what the whole text needs, as C's snprintf returns it
} out_t;

static void put(out_t *o, char c)
{
	if (o->n + 1u < o->cap)
		o->buf[o->n] = c;
	o->n++;
}

static void pad(out_t *o, char c, int n)
{
	while (n-- > 0)
		put(o, c);
}

int snprintf(char *buf, size_t cap, const char *fmt, ...)
{
	out_t o = { buf, cap, 0 };
	va_list ap;
	va_start(ap, fmt);
	for (; *fmt; fmt++) {
		if (*fmt != '%') {
			put(&o, *fmt);
			continue;
		}
		fmt++;
		bool left = false, zero = false, neg = false;
		int width = 0, prec = -1;
		for (;; fmt++) {
			if (*fmt == '-')
				left = true;
			else if (*fmt == '0')
				zero = true;
			else
				break;
		}
		for (; *fmt >= '0' && *fmt <= '9'; fmt++)
			width = width * 10 + (*fmt - '0');
		if (*fmt == '.') {
			prec = 0;
			fmt++;
			if (*fmt == '*') {
				prec = va_arg(ap, int);
				fmt++;
			} else {
				for (; *fmt >= '0' && *fmt <= '9'; fmt++)
					prec = prec * 10 + (*fmt - '0');
			}
		}
		// int, long and size_t are 32 bits on the radio; the host test has a 64-bit long
		bool wide = *fmt == 'l' || *fmt == 'z';
		if (wide)
			fmt++;
		int shorts = 0;
		for (; !wide && *fmt == 'h'; fmt++)
			shorts++;
		char tmp[3 * sizeof(long)];
		const char *s = tmp;
		int len = 0;
		unsigned base = 10;
		switch (*fmt) {
		case 'd':
		case 'i':
		case 'x':
		case 'X':
		case 'u': {
			unsigned long v;
			if (*fmt == 'd' || *fmt == 'i') {
				long d = wide ? va_arg(ap, long) : va_arg(ap, int);
				d = shorts == 0 ? d : shorts == 1 ? (short)d : (signed char)d;
				neg = d < 0;
				v = neg ? 0ul - (unsigned long)d : (unsigned long)d;
			} else {
				v = wide ? va_arg(ap, unsigned long) : va_arg(ap, unsigned int);
				v = shorts == 0 ? v : shorts == 1 ? (unsigned short)v : (unsigned char)v;
			}
			if (*fmt == 'x' || *fmt == 'X')
				base = 16;
			char *p = tmp + sizeof tmp;
			for (; v; v /= base) {
				unsigned d = (unsigned)(v % base);
				*--p = (char)(d < 10 ? '0' + d : (*fmt == 'X' ? 'A' : 'a') + d - 10);
			}
			s = p;
			len = (int)(tmp + sizeof tmp - p);
			break;
		}
		case 'c':
			tmp[0] = (char)va_arg(ap, int);
			len = 1;
			break;
		case 's':
			s = va_arg(ap, const char *);
			if (s == NULL)
				s = "(null)";
			while ((prec < 0 || len < prec) && s[len])
				len++;
			break;
		case '%':
			put(&o, '%');
			continue;
		default:
			// unknown: its argument's size is unknown too, so nothing after it can be read safely
			put(&o, '%');
			put(&o, '?');
			goto done;
		}
		int zeros = 0;
		if (*fmt != 's' && *fmt != 'c') {
			if (prec < 0) {
				zeros = len == 0;	// 0 has one digit
				if (zero && !left && width > len + zeros + neg)
					zeros = width - len - neg;
			} else if (prec > len) {
				zeros = prec - len;
			}
		}
		int fill = width - len - zeros - neg;
		if (!left)
			pad(&o, ' ', fill);
		if (neg)
			put(&o, '-');
		pad(&o, '0', zeros);
		for (int i = 0; i < len; i++)
			put(&o, s[i]);
		if (left)
			pad(&o, ' ', fill);
	}
done:
	va_end(ap);
	if (cap)
		buf[o.n < cap ? o.n : cap - 1u] = '\0';
	return (int)o.n;
}

char *strstr(const char *hay, const char *needle)
{
	for (;; hay++) {
		size_t i = 0;
		while (needle[i] && hay[i] == needle[i])
			i++;
		if (needle[i] == '\0')
			return (char *)hay;
		if (*hay == '\0')
			return NULL;
	}
}
#endif
