// SPDX-License-Identifier: MIT
#ifndef M17HD_VIEW_H
#define M17HD_VIEW_H
#include "config.h"
#if CONFIG_M17LINK_HD_RX && CONFIG_DEBUGLINK
#include "debuglink/debuglink.h"
void m17hd_view(dl_text_t *t);		// after the m17_rx section's lines (core/debuglink/debuglink_view_m17_rx.c)
#endif
#endif
