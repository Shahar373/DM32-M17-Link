// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// m17link_prefstore.h. Compiled only with CONFIG_M17LINK_FP21
#include "config.h"

#if CONFIG_M17LINK_FP21
#include "codeplug/m17link_prefstore.h"
#include "codeplug/codeplug.h"
#include "codeplug/codeplug_kv.h"

int m17link_prefstore_read(uint8_t *buf, uint16_t cap)
{
	if (codeplug_foreign())
		return M17LINK_PREFS_LATER;
	uint16_t length, entries;
	codeplug_kv_state_t st = codeplug_kv_info(&length, &entries);
	if (st != CODEPLUG_KV_VALID && st != CODEPLUG_KV_EMPTY)
		return M17LINK_PREFS_LOCKED;
	int n = codeplug_kv_get(M17LINK_PREFSTORE_KEY, buf, cap);
	if (n < 0)
		return 0;
	return n > (int)cap ? M17LINK_PREFS_LOCKED : n;
}

bool m17link_prefstore_write(const uint8_t *buf, uint16_t len)
{
	// the same refusals as a read, checked at the time of the write
	if (codeplug_foreign())
		return false;
	uint16_t length, entries;
	codeplug_kv_state_t st = codeplug_kv_info(&length, &entries);
	if (st != CODEPLUG_KV_VALID && st != CODEPLUG_KV_EMPTY)
		return false;
	return codeplug_kv_set(M17LINK_PREFSTORE_KEY, buf, len);
}
#else
typedef int m17link_prefstore_not_built_t;
#endif
