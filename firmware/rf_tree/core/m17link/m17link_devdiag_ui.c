// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// The Device info screen (overlay 1400, CONFIG_M17LINK_DEVDIAG): one list of what the device diagnostics snapshot
// holds, English or Hebrew, "-" where this radio has no measurement. Read only: no row changes anything. The
// snapshot is refreshed when the screen opens and then at most once a second while it stays open (no background
// work once it is closed). Opened with m17l_devdiag_open(); no menu row is added here: the menu owner places it
// (M17L_DEVDIAG_MENU_ROW in m17link_devdiag_ui.h, docs/phase26a/INTEGRATION_REQUESTS.md)
#include "config.h"

#if CONFIG_M17LINK_DEVDIAG
#include <string.h>
#include "hal_time.h"
#include "ui/ui.h"
#include "ui/ui_screens.h"
#include "ui/ui_nav.h"
#include "ui/i18n.h"
#include "ui/fmt.h"
#include "m17link/m17link_devdiag.h"
#include "m17link/m17link_devdiag_ui.h"

static const struct {
	uint8_t row;
	tr_id_t label;
} dd_rows[] = {
	{M17L_DR_PRODUCT, TRN(M17D_ROW_PRODUCT, "Product")},
	{M17L_DR_FIRMWARE, TRN(M17D_ROW_FIRMWARE, "Firmware")},
	{M17L_DR_COMMIT, TRN(M17D_ROW_COMMIT, "Commit")},
	{M17L_DR_PROFILE, TRN(M17D_ROW_PROFILE, "Build profile")},
	{M17L_DR_BUILD, TRN(M17D_ROW_BUILD, "Build time")},
	{M17L_DR_HARDWARE, TRN(M17D_ROW_HARDWARE, "Hardware")},
	{M17L_DR_UPTIME, TRN(M17D_ROW_UPTIME, "Uptime")},
	{M17L_DR_RESET, TRN(M17D_ROW_RESET, "Last reset")},
	{M17L_DR_CRASH, TRN(M17D_ROW_CRASH, "Crash record")},
	{M17L_DR_DIAG, TRN(M17D_ROW_DIAG, "Diagnostics")},
	{M17L_DR_HEAP_FREE, TRN(M17D_ROW_HEAP_FREE, "Heap free")},
	{M17L_DR_HEAP_MIN, TRN(M17D_ROW_HEAP_MIN, "Heap lowest")},
	{M17L_DR_STACK_MIN, TRN(M17D_ROW_STACK_MIN, "Stack lowest")},
	{M17L_DR_BATT_V, TRN(M17D_ROW_BATT_V, "Battery")},
	{M17L_DR_BATT_PCT, TRN(M17D_ROW_BATT_PCT, "Battery level")},
	{M17L_DR_BATT_WARN, TRN(M17D_ROW_BATT_WARN, "Battery warning")},
	{M17L_DR_CHARGING, TRN(M17D_ROW_CHARGING, "Charging")},
	{M17L_DR_GPS, TRN(M17D_ROW_GPS, "GPS")},
	{M17L_DR_GPS_FIX, TRN(M17D_ROW_GPS_FIX, "GPS fix")},
	{M17L_DR_GPS_SATS, TRN(M17D_ROW_GPS_SATS, "Satellites")},
	{M17L_DR_GPS_AGE, TRN(M17D_ROW_GPS_AGE, "Fix age")},
	{M17L_DR_MSGS, TRN(M17D_ROW_MSGS, "Messages in/sent")},
	{M17L_DR_CODEC, TRN(M17D_ROW_CODEC, "Voice codec")},
	{M17L_DR_AUDIO_ERR, TRN(M17D_ROW_AUDIO_ERR, "Audio under/over")},
	{M17L_DR_ERRORS, TRN(M17D_ROW_ERRORS, "Errors logged")},
	{M17L_DR_ERR_DROPPED, TRN(M17D_ROW_ERR_DROPPED, "Errors dropped")},
};
#define DD_ROWS (sizeof dd_rows / sizeof dd_rows[0])

static m17l_diag_snap_t dd_snap M17LINK_COLD;	// static: the UI task's stack is small
static uint32_t dd_at;
static bool dd_have;

static void dd_refresh(void)
{
	uint32_t now = hal_millis();
	if (dd_have && now - dd_at < 1000u)
		return;
	if (m17l_devdiag_snapshot(&dd_snap)) {	// busy (the debug link is taking one): keep the last
		dd_have = true;
		dd_at = now;
	}
}

static uint16_t dd_count(void)
{
	dd_refresh();
	return (uint16_t)DD_ROWS;
}

// Words in the values are translated here; numbers and names stay as the snapshot gives them
static const char *dd_word(unsigned row, const char *v)
{
	switch (row) {
	case M17L_DR_BATT_WARN:
		if (strcmp(v, "OK") == 0)
			return TR(M17D_VAL_OK, "OK");
		if (strcmp(v, "LOW") == 0)
			return TR(M17D_VAL_LOW, "Low");
		if (strcmp(v, "CRIT") == 0)
			return TR(M17D_VAL_CRITICAL, "Critical");
		break;
	case M17L_DR_GPS:
		if (strcmp(v, "none") == 0)
			return TR(M17D_VAL_NO_GPS, "Not fitted");
		if (strcmp(v, "off") == 0)
			return TR(M17D_VAL_OFF, "Off");
		if (strcmp(v, "on") == 0)
			return TR(M17D_VAL_ON, "On");
		if (strcmp(v, "on, silent") == 0)
			return TR(M17D_VAL_SILENT, "On, no data");
		break;
	case M17L_DR_GPS_FIX:
	case M17L_DR_CRASH:
	case M17L_DR_CHARGING:
		if (strcmp(v, "yes") == 0 || strcmp(v, "1") == 0)
			return TR(M17D_VAL_YES, "Yes");
		if (strcmp(v, "no") == 0 || strcmp(v, "0") == 0)
			return TR(M17D_VAL_NO, "No");
		break;
#if CONFIG_M17LINK_NAV4
	case M17L_DR_RESET: {	// crash_reset_name()'s words
		static const struct { const char *name; tr_id_t word; } why[] = {
			{ "unknown", TRN(M17N_RST_UNKNOWN, "unknown") },
			{ "power", TRN(M17N_RST_POWER, "power") },
			{ "software", TRN(M17N_RST_SOFTWARE, "software") },
			{ "watchdog", TRN(M17N_RST_WATCHDOG, "watchdog") },
			{ "brownout", TRN(M17N_RST_BROWNOUT, "brownout") },
			{ "pin", TRN(M17N_RST_PIN, "pin") },
			{ "warm", TRN(M17N_RST_WARM, "warm") },
		};
		for (unsigned i = 0; i < sizeof why / sizeof why[0]; i++)
			if (strcmp(v, why[i].name) == 0)
				return tr(why[i].word);
		break;
	}
#endif
	default:
		break;
	}
	return v;
}

static void dd_item(uint16_t i, ui_item_t *it)
{
	if (i >= DD_ROWS)
		return;
	char v[sizeof it->value];
	str_copy(it->label, sizeof it->label, tr(dd_rows[i].label));
	bool known = dd_have && m17l_diag_value(&dd_snap, dd_rows[i].row, v, sizeof v);
	if (!dd_have)
		str_copy(v, sizeof v, "-");
	str_copy(it->value, sizeof it->value, known ? dd_word(dd_rows[i].row, v) : "-");
	if (!known)
		it->flags |= UI_ITEM_DIM;
	else if ((dd_rows[i].row == M17L_DR_BATT_WARN && dd_snap.batt_level != 0) ||
		 (dd_rows[i].row == M17L_DR_CRASH && dd_snap.crash_valid == 1) ||
		 (dd_rows[i].row == M17L_DR_STACK_MIN && dd_snap.stk_warn != M17L_DIAG_U8_NONE && dd_snap.stk_warn > 0))
		it->flags |= UI_ITEM_WARN;
}

static const char *dd_body(void)
{
	return TR(M17D_FOOT, "Read only. A dash means this radio does not measure the value.");
}

const ui_scr_def_t m17l_devdiag_screen = {
	.name = "m17d-info", .flags = SF_LIST, .prefix = TRN(M17D_TITLE, "Device info"),
	.hint = TRN(HINT_BACK, "Back"), .count = dd_count, .item = dd_item, .body = dd_body,
};

void m17l_devdiag_open(void)
{
	dd_have = false;	// a fresh snapshot each time the screen opens
	ui_push(SCR_M17L_DEVDIAG, 0);
}

#endif
