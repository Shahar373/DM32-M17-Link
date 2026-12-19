/* SPDX-License-Identifier: MIT
 * Host-only shim so Python (ctypes) can drive m17l_aplmin. Not part of any firmware image. */
#include <stdlib.h>
#include "m17l_aplmin.h"

aplm_rx_t *shim_rx_new(uint32_t mask, uint32_t ttl) { aplm_rx_t *r = malloc(sizeof *r); if (r) aplm_rx_init(r, mask, ttl); return r; }
void shim_rx_free(aplm_rx_t *r) { free(r); }
const uint8_t *shim_rx_buf(aplm_rx_t *r) { return r->buf; }
uint32_t shim_rx_len(aplm_rx_t *r) { return r->msg_len; }
uint32_t shim_rx_kind(aplm_rx_t *r) { return r->kind; }
uint32_t shim_rx_have(aplm_rx_t *r) { return r->have; }
uint32_t shim_rx_count(aplm_rx_t *r) { return r->active ? r->count : 0; }
uint32_t shim_rx_stat(aplm_rx_t *r, int i) { const uint32_t *s = (const uint32_t *)&r->st; return s[i]; }
size_t shim_rx_sizeof(void) { return sizeof(aplm_rx_t); }
size_t shim_tx_sizeof(void) { return sizeof(aplm_tx_t); }
aplm_tx_t *shim_tx_new(void) { return calloc(1, sizeof(aplm_tx_t)); }
void shim_tx_free(aplm_tx_t *t) { free(t); }
int shim_tx_done(aplm_tx_t *t) { return t->done; }

aplm_do_rx_t *shim_do_new(void) { return calloc(1, sizeof(aplm_do_rx_t)); }
void shim_do_free(aplm_do_rx_t *r) { free(r); }
const uint8_t *shim_do_data(aplm_do_rx_t *r) { return r->buf + 2; }
uint32_t shim_do_len(aplm_do_rx_t *r) { return r->len; }
size_t shim_do_sizeof(void) { return sizeof(aplm_do_rx_t); }
