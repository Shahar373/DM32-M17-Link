// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2 persistent preferences on the radio: one key of RadioFoundry's codeplug settings area (codeplug_kv.h), which
// rewrites its sector through the storage journal (old or new after a power cut) and skips an unchanged value. No
// flash area of its own, nothing outside that sector, and never over another firmware's codeplug.
#include "m17link/m17link_prefs.h"
#if CONFIG_M17LINK_PREFS
#include <string.h>
#include "codeplug/codeplug.h"
#include "codeplug/codeplug_kv.h"
#include "storage/storage.h"

// docs/spec/codeplug-settings.md assigns keys upward from 0x0001; this one is far from them
#define KEY_PREFS	0x7D17u

static struct {
	volatile bool pending, failed;
	uint8_t n;
	uint8_t buf[M17L_SET_MAX_BYTES];
} kv;

int m17l_prefs_port_read(uint8_t *buf, size_t cap, bool *writable)
{
	*writable = false;
	if (!storage_ready()) {
		return -1;
	}
	if (codeplug_foreign()) {
		return 0;
	}
	uint16_t len, entries;
	codeplug_kv_state_t s = codeplug_kv_info(&len, &entries);
	// A damaged or newer area is not rewritten from here: that could lose what else it held
	*writable = s == CODEPLUG_KV_EMPTY || s == CODEPLUG_KV_VALID;
	int n = codeplug_kv_get(KEY_PREFS, buf, (uint16_t)cap);
	return n < 0 ? 0 : n > (int)cap ? (int)cap : n;	// a longer value fails the record's own length check
}

static void write_job(void *ctx)
{
	(void)ctx;
	if (codeplug_foreign() || !codeplug_kv_set(KEY_PREFS, kv.buf, kv.n)) {
		kv.failed = true;
	}
	kv.pending = false;
}

bool m17l_prefs_port_write(const uint8_t *buf, size_t len)
{
	if (kv.pending || len > sizeof kv.buf || storage_job_busy()) {
		return false;
	}
	memcpy(kv.buf, buf, len);
	kv.n = (uint8_t)len;
	kv.pending = true;
	if (!storage_job_post(write_job, NULL)) {
		kv.pending = false;
		return false;
	}
	return true;
}

bool m17l_prefs_port_failed(void)
{
	bool f = kv.failed;
	kv.failed = false;
	return f;
}
#endif
