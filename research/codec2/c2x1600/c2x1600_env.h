// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
//
// c2x1600_envelope: c2fx 1.0.0's c2fx_envelope with a cheaper DFT: exact cis values from a 512-entry cosine table
// (2 KB of flash) instead of c2fx's per-bin rotation recurrence, and bins b and 256 - b from one set of
// products. Not bit-identical to c2fx_envelope, but within one count of log2 in Q11 on the spectra (test_c2x1600
// check 9); profile and quality in docs/development/CODEC2_NATIVE_RESEARCH.md, "Phase 5B".
#ifndef C2X1600_ENV_H
#define C2X1600_ENV_H

#include <stdint.h>

#include "c2fx_internal.h"

#define C2X1600_ENV_BINS 256
#define C2X1600_ENV_ORDER 10

void c2x1600_envelope(c2fx_priv_subframe *sub, int32_t log_den[C2X1600_ENV_BINS], int32_t log_num[C2X1600_ENV_BINS],
                      int32_t log_p[C2X1600_ENV_BINS]);

#endif
