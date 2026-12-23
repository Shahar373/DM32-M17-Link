// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3 laboratory: the radio's side of HDRAW version 1 (docs/hd-data/RAW_FRAME_INTERFACE.md), the receive
// half. KISS data frames on port 3 of the M17 host link; runs in the host link task only.
//
// There is no transmitter behind it. HELLO says so (no flag set), and every TX_BEGIN and TX_COMMIT is answered with
// "refused, no transmitter in this firmware"; TX_DATA is dropped unread: there is nowhere to keep it.
#ifndef M17HD_RAW_H
#define M17HD_RAW_H

#include "config.h"
#if CONFIG_M17LINK_HD_DATA
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define M17HD_RAW_PORT		3u
#define M17HD_RAW_LEASE_MS	30000u	// frames stop this long after the last HELLO or RX_ENABLE
#define M17HD_RAW_OUT		404u	// the longest message, every byte escaped

void m17hd_raw_feed(const uint8_t *payload, size_t len, uint32_t now_ms);	// one port 3 frame from the computer
size_t m17hd_raw_next(uint8_t *out, size_t max, uint32_t now_ms);		// one whole KISS frame for it, 0: none
void m17hd_raw_stop(void);						// the host session is over

typedef struct { uint32_t in, bad, refused, out; bool on; } m17hd_raw_stats_t;
const m17hd_raw_stats_t *m17hd_raw_stats(void);
#endif
#endif
