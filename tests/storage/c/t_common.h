/* SPDX-License-Identifier: MIT */
/* Tiny test helpers for the Phase 18A storage tests (host, SIMULATION). */
#ifndef T_COMMON_H
#define T_COMMON_H
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int t_fail, t_pass;
#define CHECK(c) do { if (c) { t_pass++; } else { t_fail++; \
    fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #c); } } while (0)
#define CHECK_EQ(a, b) do { long long _a = (long long)(a), _b = (long long)(b); if (_a == _b) { t_pass++; } else { \
    t_fail++; fprintf(stderr, "%s:%d: %s == %lld, expected %s == %lld\n", __FILE__, __LINE__, #a, _a, #b, _b); } } while (0)
#define T_DONE(name) do { printf("%s: %d passed, %d failed\n", name, t_pass, t_fail); return t_fail ? 1 : 0; } while (0)

static unsigned char t_work[4096] __attribute__((aligned(8)));
#endif
