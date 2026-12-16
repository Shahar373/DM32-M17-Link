/* SPDX-License-Identifier: MIT */
/*
 * The Phase 19A storage interface (firmware/apps/m17l_conv.h: m17l_conv_store_t) served by the M17P record store.
 * Research adapter, Phase 18B.4. HOST / SIMULATION only: it is compiled against the firmware headers read-only and
 * runs on synthetic flash; nothing in firmware/ calls it.
 *
 * Each m17l_conv_store_t record (M17L_STORE_REC_MSGR = 1, M17L_STORE_REC_CONV = 2, or any later number) becomes one
 * M17P record of type M17P_T_IMAGE with id = the record number. M17P writes the new copy, commits it, then retires
 * the old one, so a write cut short leaves the previous image readable (the interface's rule: "a failed or torn write
 * must leave the previous record readable, or no record at all").
 */
#ifndef M17P_CONV_STORE_H
#define M17P_CONV_STORE_H

#include "m17l_conv.h"
#include "m17s.h"

#define M17P_T_IMAGE 0x60u      /* whole application images (Phase 19A records), id = record number */

typedef struct {
    m17s_t *s;
    unsigned reads, writes, failures;
    int last_err;
} m17p_conv_store_t;

void m17p_conv_store_init(m17p_conv_store_t *ps, m17s_t *s, m17l_conv_store_t *ops);

#endif
