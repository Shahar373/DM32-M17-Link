// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Host shim: c2fx's five external DSP hooks (c2fx_dsp.h, -DC2FX_EXTERNAL_DSP) on RadioFoundry's MBE DSP (core/mbe,
// MIT), as the firmware wires them in core/mbe/m17_codec_port.c without the profiling counters. With it the host runs
// the radio's FFT, log2, exp2 and cosine, so host instruction profiles rank what the radio actually executes.
#include <stdint.h>
#include "mbe_dsp.h"

int32_t c2fx_cos(uint32_t phase) { return mbe_cos_i(phase); }
int32_t c2fx_exp2_q11(int32_t x) { return mbe_exp2_q11(x); }
int32_t c2fx_log2_q11(uint32_t x) { return mbe_log2_q11(x); }
void c2fx_rfft512(int32_t *buf) { mbe_rfft(buf); }
void c2fx_irfft512(int32_t *buf) { mbe_irfft(buf); }
