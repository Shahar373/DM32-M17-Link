// SPDX-License-Identifier: MIT
// Small doors into the receiver for emulate.py; compiled for the radio's processor, but no part of the receiver and not counted.
#include "lrd50.h"
uint32_t t_size(int w) { return w == 0 ? sizeof(lrd_t) : w == 1 ? sizeof(lrd_par_t) : w == 2 ? sizeof(lrd_tx_t) : sizeof(lrd_text_t); }
const void *t_bits(const lrd_t *d) { return d->bits; }
const void *t_tag(const lrd_t *d) { return d->tag; }
const void *t_soft(const lrd_t *d) { return d->u.r.soft; }
uint32_t t_state(const lrd_t *d) { return d->state; }
uint32_t t_fmt(const lrd_t *d) { return d->fmt; }
uint32_t t_start(const lrd_t *d) { return d->start; }
uint32_t t_f0(const lrd_t *d) { return d->f0; }
