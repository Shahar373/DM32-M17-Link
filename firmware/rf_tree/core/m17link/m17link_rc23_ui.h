// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// RC2.3 Phase C1 (overlay 1696, CONFIG_M17LINK_RC23 on the RC2.1 menu): the Location menu's telemetry pages. DRY RUN:
// nothing here transmits, queues or stores anything (docs/rc2-3/PHASE_C1.md)
#ifndef M17LINK_RC23_UI_H
#define M17LINK_RC23_UI_H
#include <stdbool.h>
#include <stdint.h>
#include "config.h"
#if CONFIG_M17LINK_RC23 && CONFIG_M17LINK_RC21
#include "ui/ui_screens.h"
#include "ui/ui_nav.h"
#include "ui/fmt.h"
extern const ui_scr_def_t m17t_loc_screen, m17t_gw_screen, m17t_pick_screen, m17t_confirm_screen, m17t_share_screen,
	m17t_policy_screen, m17t_dev_screen, m17t_peer_screen, m17t_stats_screen;
// The main menu's Location row: "New report" while a peer report arrived that the Peer page has not shown
void m17t_hub_value(ui_item_t *it);
// Home's status line: appends the telemetry words (dry run while sharing is chosen, a new peer report). The color:
// 0 nothing added, 1 plain, 2 warning
uint8_t m17t_home_status(sbuf_t *b, bool empty);	// empty: nothing in b yet
#if CONFIG_M17LINK_NAV4
extern const ui_scr_def_t m17n_now_screen;	// FP3.1: everything about the link on one read-only page
// Home's second status line (idle, handheld): the GPS at the start side, the Gateway at the end side ("" when none is
// chosen). True: that side is a state the operator wants green
bool m17t_home_gps(sbuf_t *b);
bool m17t_home_gateway(sbuf_t *b);
#endif
#if CONFIG_M17LINK_NAV4
// The quiet Home's rows under RadioFoundry's lines, the Now page's own label and value: transmission, signal, GPS, Gateway
#define M17N_HOME_ROWS	4u
void m17n_home_row(unsigned i, ui_item_t *it);
#endif
void m17t_share_status(ui_item_t *it);	// a row's value: what location sharing really does now (FP2, F-03)
#endif
#endif
