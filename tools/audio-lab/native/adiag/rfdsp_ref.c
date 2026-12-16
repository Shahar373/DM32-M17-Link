// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Phase 22B, host only: RadioFoundry's mic high-pass and limiter (core/dsp/hpf1.h, miclimit.h, MIT, from a fetched
// RadioFoundry tree; not copied into this repository) behind a ctypes ABI, so the lab's Python ports (audiolab/rfdsp.py)
// can be checked against them sample for sample. Built only when CMake is given AL_RF_TREE.
#include <stdint.h>
#include "hpf1.h"
#include "miclimit.h"

#if defined(_WIN32)
#define RR_API __declspec(dllexport)
#else
#define RR_API __attribute__((visibility("default")))
#endif

// The M17 TX chain of core/m17/m17Voice.c tx_block(): hpf1 at 120 Hz, then miclimit at set_q8 when it is not unity.
// n samples in whole blocks of `block`; out may be in. Returns the limiter's lowest gain (Q8).
RR_API int rr_m17_tx_chain(const int16_t *in, int16_t *out, uint32_t n, uint32_t block, uint16_t set_q8, int hpf_on)
{
    hpf1_t f;
    miclimit_t l;
    hpf1_reset(&f, n ? in[0] : 0);
    miclimit_reset(&l, set_q8);
    for (uint32_t i = 0; i + block <= n; i += block) {
        if (hpf_on)
            hpf1_block(&f, HPF1_K12(120, 8000), in + i, out + i, block);
        else
            for (uint32_t j = 0; j < block; j++) out[i + j] = in[i + j];
        if (set_q8 != MICLIMIT_UNITY)
            miclimit_block(&l, set_q8, out + i, out + i, (uint16_t)block);
    }
    return l.low_q8;
}

RR_API int rr_db_q8(int db) { return miclimit_db_q8(db); }
RR_API int rr_add_db(int q8, int db) { return miclimit_add_db((uint16_t)q8, db); }
