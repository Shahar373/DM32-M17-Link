// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Debug link view sections of the device diagnostics (overlay 1400, docs/phase26a/TELEMETRY_SCHEMA.md), read only:
//   50 m17_diag        the snapshot (dd.*), every level
//   51 m17_diag_audio  the audio interface (da.*), CONFIG_M17LINK_DEVDIAG=2
//   52 m17_diag_err    the error log's entries (de.*), CONFIG_M17LINK_DEVDIAG=2
// Each takes one snapshot when asked (on the host task) and runs nothing in the background.
#ifndef M17LINK_DEVDIAG_VIEW_H
#define M17LINK_DEVDIAG_VIEW_H

#include "config.h"
#include "debuglink/dl_fmt.h"

#if CONFIG_M17LINK_DEVDIAG
#include "radio/radio.h"
void m17link_devdiag_view(const radio_view_t *v, dl_text_t *t);
#if CONFIG_M17LINK_DEVDIAG >= 2
void m17link_devdiag_audio_view(const radio_view_t *v, dl_text_t *t);
void m17link_devdiag_err_view(const radio_view_t *v, dl_text_t *t);
#endif
#if M17L_DIAG_ATEST
void m17link_devdiag_atest_view(const radio_view_t *v, dl_text_t *t);
#endif
#endif

#endif
