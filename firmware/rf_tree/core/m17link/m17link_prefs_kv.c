// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2.1 kept preferences on the radio: one key of RadioFoundry's codeplug settings area (codeplug_kv.h), which
// rewrites its sector through the storage journal (old or new after a power cut) and skips an unchanged value. No
// flash area of its own, nothing outside that sector, and never over another firmware's codeplug.
#include "m17link/m17link_prefs.h"
#if CONFIG_M17LINK_FP21
#include <string.h>
#include "cps/cps_gate.h"	// CPS_GATE_OWN
#include "codeplug/codeplug.h"
#include "codeplug/codeplug_kv.h"
#include "storage/storage.h"

// docs/spec/codeplug-settings.md: 0x8000-0xFFFE are for development, and tools and CPS writes keep keys they don't
// know. A release needs a key assigned by RadioFoundry. 0x7D17 is where the FP2 channel-management branch kept its record: read
// when the other is not there, never written or removed
#define KEY_PREFS	0x8D17u
#define KEY_PREFS_OLD	0x7D17u

static struct {
	volatile bool pending, failed;
	uint8_t n;
	uint8_t buf[M17L_SET_MAX_BYTES];
} kv;

// A damaged or newer area is not rewritten from here: that could lose what else it held
static bool area_ok(void)
{
	uint16_t len, entries;
	codeplug_kv_state_t s = codeplug_kv_info(&len, &entries);
	return s == CODEPLUG_KV_EMPTY || s == CODEPLUG_KV_VALID;
}

int m17l_prefs_port_read(uint8_t *buf, size_t cap)
{
	if (!storage_ready() || codeplug_foreign()) {
		return M17L_PREFS_LATER;
	}
	if (!area_ok()) {
		return M17L_PREFS_LOCKED;
	}
	int n = codeplug_kv_get(KEY_PREFS, buf, (uint16_t)cap);
	if (n < 0) {
		n = codeplug_kv_get(KEY_PREFS_OLD, buf, (uint16_t)cap);
	}
	return n < 0 ? 0 : n > (int)cap ? M17L_PREFS_LOCKED : n;
}

#if CONFIG_M17LINK_HD_TX
// Factory reset, in the storage task: both records go. True also when there is no area of ours that could hold them
bool m17link_prefs_forget(void)
{
	static const codeplug_kv_op_t gone[] = { { KEY_PREFS, CODEPLUG_KV_REMOVE, NULL }, { KEY_PREFS_OLD, CODEPLUG_KV_REMOVE, NULL } };

	return codeplug_foreign() || !area_ok() || codeplug_kv_write(gone, 2);
}
#endif

static void write_job(void *ctx)
{
	(void)ctx;
	// the same refusals as a read, checked again at the time of the write
	if (codeplug_foreign() || !area_ok() || !codeplug_kv_set(KEY_PREFS, kv.buf, kv.n)) {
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
	if (!storage_job_post(write_job, CPS_GATE_OWN)) {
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
