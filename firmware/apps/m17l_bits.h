/* SPDX-License-Identifier: MIT */
/* A most-significant-bit-first bit writer/reader over a fixed buffer (D1 and DT1 bodies). Header only, no allocation.
 * Fields are at most 26 bits wide; writing past the end is ignored and reading past it returns 0 (callers size their
 * buffers exactly, and the unit tests check the total width). */
#ifndef M17L_BITS_H
#define M17L_BITS_H

#include <stdint.h>
#include <string.h>

typedef struct {
    uint8_t *buf;
    uint16_t len;     /* bytes */
    uint16_t pos;     /* bits */
} m17l_bits_t;

static inline void m17l_bits_init(m17l_bits_t *b, uint8_t *buf, uint16_t len)
{
    b->buf = buf;
    b->len = len;
    b->pos = 0;
}

static inline void m17l_bits_put(m17l_bits_t *b, uint32_t v, unsigned w)
{
    if (b->pos == 0)
        memset(b->buf, 0, b->len);
    for (unsigned i = w; i-- > 0;) {
        if (b->pos >= 8u * b->len)
            return;
        if ((v >> i) & 1u)
            b->buf[b->pos >> 3] |= (uint8_t)(0x80u >> (b->pos & 7u));
        b->pos++;
    }
}

typedef struct {
    const uint8_t *buf;
    uint16_t len;     /* bytes */
    uint16_t pos;     /* bits */
} m17l_bitr_t;

static inline void m17l_bitr_init(m17l_bitr_t *b, const uint8_t *buf, uint16_t len)
{
    b->buf = buf;
    b->len = len;
    b->pos = 0;
}

static inline uint32_t m17l_bits_get(m17l_bitr_t *b, unsigned w)
{
    uint32_t v = 0;
    for (unsigned i = 0; i < w; i++) {
        uint32_t bit = 0;
        if (b->pos < 8u * b->len)
            bit = (b->buf[b->pos >> 3] >> (7u - (b->pos & 7u))) & 1u;
        v = (v << 1) | bit;
        b->pos++;
    }
    return v;
}

#endif
