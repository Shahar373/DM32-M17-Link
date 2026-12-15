// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link menu audit (Session 3, overlay 0202): walks the DM32's menus in the simulator, 240x320 with the full
// keypad, and prints every screen reached with OK or # from Home: its path of keys, depth, screen name, row count and
// the label of each row. The output is the raw inventory behind docs/development/RADIO_MENU_AUDIT.md.
// Only OK, Down and # (the context key, "ctx": Phase 16.4, IR-19A-6, so the Chats of Messenger V2 are reached) are
// pressed. A screen that would write the codeplug or reset the radio is listed, not entered: the walk stops at
// "confirm", "discard" and "zonedel". Every step is checked against the simulator's record: a step that starts a
// transmission, queues or sends a message, sends a radio check or call alert, or writes the codeplug is reported and
// not followed; one reached through # fails --check (the simulator has no RF and no codeplug: it only counts requests).
//   m17lMenuAudit [max_depth]        default 4
//   m17lMenuAudit --check            the navigation rules instead (exit 1 on a failure): Back leaves every screen one
//                                    level up, no Tools row is a dead end, Hub 8 opens M17 messages (CONFIG_M17LINK_MENU)
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "sim/ui_sim.h"
#include "ui/ui_app.h"
#include "config.h"

#define PATH_MAX_LEN	160
#define ROWS_MAX	40

static const sim_geom_t *geom;
static int max_depth = 4;
static unsigned screens, fails, ctx_screens, external;
static bool check;

static bool go(const char *path, ui_app_status_t *st)
{
	char err[300];
	sim_reset(geom, SIM_MAP_K);
	if (path[0] && !sim_run(path, err, sizeof err))
		return false;
	ui_app_status(st);
	return true;
}

// what a step asked of the outside world (sim_reset clears the record, so this is the last path's own)
static unsigned ext_ops(void)
{
	return sim_rec.tx_count + sim_rec.codeplug_writes + sim_rec.radio_checks + sim_rec.call_alerts +
	       sim_rec.messages_sent + sim_rec.m17_queued;
}

static bool external_step(const char *path)
{
	unsigned n = ext_ops();
	if (n == 0)
		return false;
	// a step reached through # must ask for nothing; the OK walk's in-place rows (a codeplug save, a DMR text) are
	// listed as before: the simulator only counts the request, and the walk does not go past it
	bool ctx = strstr(path, "ctx") != NULL;
	external++;
	printf("%s \"%s\": external operation requested (tx %u, codeplug %u, checks %u, alerts %u, sent %u, m17 %u); not followed\n",
	       check && ctx ? "FAIL" : "# STOP", path, (unsigned)sim_rec.tx_count, (unsigned)sim_rec.codeplug_writes,
	       (unsigned)sim_rec.radio_checks, (unsigned)sim_rec.call_alerts, (unsigned)sim_rec.messages_sent,
	       (unsigned)sim_rec.m17_queued);
	if (check && ctx)
		fails++;
	return true;
}

static bool stop_at(const char *name)
{
	static const char *const stops[] = { "confirm", "discard", "zonedel", "text", "message-text", "m17-callsign",
					     "aprs-to", "satellite-tle-text", "m17-channel-destination",
					     "m17-talk-to-other", "m17-message-to", "freq-trim", "bltest" };
	for (size_t i = 0; i < sizeof stops / sizeof stops[0]; i++)
		if (strcmp(name, stops[i]) == 0)
			return true;
	return false;
}

// Lists of codeplug records: each record opens the same screen, so only the first two are followed
static bool data_list(const char *name)
{
	static const char *const lists[] = { "contacts", "channels", "zone", "zones", "recent", "chpick", "zpick",
					     "m17-talk-to", "picker" };
	for (size_t i = 0; i < sizeof lists / sizeof lists[0]; i++)
		if (strcmp(name, lists[i]) == 0)
			return true;
	return false;
}

static void walk(const char *path, int depth, const char *parent)
{
	ui_app_status_t st;
	if (!go(path, &st) || external_step(path))
		return;
	char name[48];
	snprintf(name, sizeof name, "%s", st.screen);
	unsigned count = st.count;
	screens++;
	if (check) {
		ui_app_status_t b;
		char p[PATH_MAX_LEN + 8];
		snprintf(p, sizeof p, "%s back", path);
		// text entry: Back deletes first; an unsaved edit asks first (discard), and leaves once the field is empty (RadioFoundry's rule)
		if (!stop_at(name) && (!go(p, &b) || (b.depth + 1u != st.depth &&
						strcmp(b.screen, "discard") != 0))) {
			printf("FAIL %s (%s): Back does not go one level up\n", name, path);
			fails++;
		}
		if (strcmp(name, "info") == 0 && strcmp(parent, "tools") == 0 && CONFIG_M17LINK_MENU) {
			printf("FAIL tools row (%s) opens an information page only\n", path);
			fails++;
		}
	}
	if (!check)
		printf("%*s[%s] depth=%u rows=%u parent=%s path=\"%s\"%s\n", depth * 2, "", name, st.depth, count, parent, path,
	       st.field_use ? " field" : "");
	if (count == 0 || stop_at(name) || depth >= max_depth)
		return;
	char labels[ROWS_MAX][64];
	unsigned n = count < ROWS_MAX ? count : ROWS_MAX;
	for (unsigned r = 0; r < n; r++) {
		char p[PATH_MAX_LEN];
		ui_app_status_t s;
		snprintf(p, sizeof p, "%s", path);
		for (unsigned k = 0; k < r; k++)
			strncat(p, " down", sizeof p - strlen(p) - 1);
		if (!go(p, &s) || strcmp(s.screen, name) != 0) {
			labels[r][0] = 0;
			continue;
		}
		snprintf(labels[r], sizeof labels[r], "%s", ui_app_focus_label());
		if (!data_list(name) || r < 3)
			if (!check)
			printf("%*s  %2u. %s\n", depth * 2, "", r + 1, labels[r]);
	}
	for (unsigned r = 0; r < n; r++) {
		if (data_list(name) && r >= 2)
			break;
		if (!labels[r][0])
			continue;
		char p[PATH_MAX_LEN];
		snprintf(p, sizeof p, "%s", path);
		for (unsigned k = 0; k < r; k++)
			strncat(p, " down", sizeof p - strlen(p) - 1);
		strncat(p, " ok", sizeof p - strlen(p) - 1);
		ui_app_status_t s;
		if (!go(p, &s) || external_step(p))
			continue;
		if (s.depth <= st.depth || strcmp(s.screen, name) == 0) {
			if (!check)
				printf("%*s    -> row %u acts in place (%s)%s%s\n", depth * 2, "", r + 1, s.screen,
				       s.toast[0] ? ", toast: " : "", s.toast);
			continue;
		}
		walk(p, depth + 1, name);
	}
	// # (context key) on this screen: a screen of its own (the Chats from Messages, a context menu) is walked too
	if (data_list(name))
		return;
	char p[PATH_MAX_LEN];
	ui_app_status_t s;
	snprintf(p, sizeof p, "%s ctx", path);
	if (!go(p, &s) || external_step(p))
		return;
	if (s.depth <= st.depth || strcmp(s.screen, name) == 0) {
		if (!check && (strcmp(s.screen, name) != 0 || s.toast[0]))
			printf("%*s    -> # acts in place (%s)%s%s\n", depth * 2, "", s.screen, s.toast[0] ? ", toast: " : "",
			       s.toast);
		return;
	}
	if (!check)
		printf("%*s    -> # opens %s\n", depth * 2, "", s.screen);
	ctx_screens++;
	walk(p, depth + 1, name);
}

int main(int argc, char **argv)
{
	if (argc > 1 && strcmp(argv[1], "--check") == 0)
		check = true;
	else if (argc > 1)
		max_depth = atoi(argv[1]);
	geom = sim_geom_find("240x320");
	if (geom == NULL)
		return 1;
	walk("ok", 0, "home");
	if (check && CONFIG_M17LINK_MENU && CONFIG_M17LINK_APPS) {
		static const struct { const char *path, *screen; unsigned depth; } want[] = {
			{ "ok 8", "m17a-msgs", 2 }, { "ok 8 back", "hub", 1 }, { "ok 8 back back", "home", 0 },
			{ "ok 8 down ok", "m17a-quick", 3 }, { "ok 6 0", "m17link", 3 },
		};
		for (size_t i = 0; i < sizeof want / sizeof want[0]; i++) {
			ui_app_status_t s;
			if (!go(want[i].path, &s) || strcmp(s.screen, want[i].screen) != 0 || s.depth != want[i].depth) {
				printf("FAIL \"%s\": %s at depth %u, want %s at %u\n", want[i].path, s.screen, s.depth,
				       want[i].screen, want[i].depth);
				fails++;
			}
		}
	}
	printf("# %u screens (%u reached through #, %u external steps refused)%s\n", screens, ctx_screens, external,
	       check ? (fails ? ", FAILED" : ", navigation checks passed") : "");
	return fails ? 1 : 0;
}
