// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2.1: M17Link's settings record (m17link_apps/m17l_settings.h) as one key of the codeplug settings area
// (codeplug_kv.h): journaled sector rewrite, so a power cut leaves the old record or the new one; no write when
// nothing changes. Never touches calibration, channels or zones. Compiled only with CONFIG_M17LINK_FP21
#ifndef M17LINK_PREFSTORE_H
#define M17LINK_PREFSTORE_H

#include <stdbool.h>
#include <stdint.h>

// A key of the development range (0x8000-0xFFFE): tools and CPS writes keep keys they don't know
#define M17LINK_PREFSTORE_KEY	0x8D17u

#define M17LINK_PREFS_LATER	(-1)	// not now (another firmware's codeplug, not yet taken over): ask again
#define M17LINK_PREFS_LOCKED	(-2)	// an area of a newer version or a corrupt one, or a record too long for buf:
					// use the defaults and write nothing

// The record's length (0: none), or one of the above
int m17link_prefstore_read(uint8_t *buf, uint16_t cap);
// From a storage job. False, and nothing written, where read would not give a length, or the write failed
bool m17link_prefstore_write(const uint8_t *buf, uint16_t len);

#endif
