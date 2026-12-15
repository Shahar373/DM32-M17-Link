/* SPDX-License-Identifier: MIT -- research adapter for BearSSL (br_aes_<impl>_ctr_*) */
#include <string.h>
#include "adapter.h"
#include "bearssl_block.h"
#ifndef BR_IMPL
#define BR_IMPL ct
#endif
#define CAT3(a,b,c) a##b##c
#define X3(a,b,c) CAT3(a,b,c)
#define KEYS X3(br_aes_, BR_IMPL, _ctr_keys)
#define INIT X3(br_aes_, BR_IMPL, _ctr_init)
#define RUN  X3(br_aes_, BR_IMPL, _ctr_run)
static KEYS ctx;
const size_t p17a_ctx_size = sizeof(KEYS);
#define STR2(x) #x
#define STR(x) STR2(x)
const char *p17a_lib_name(void) { return "bearssl-aes_" STR(BR_IMPL); }
int p17a_init(const uint8_t key[32]) { INIT(&ctx, key, 32); return 0; }
int p17a_ctr(const uint8_t ctr0[16], const uint8_t *in, uint8_t *out, size_t len)
{
    uint32_t cc = ((uint32_t)ctr0[12] << 24) | ((uint32_t)ctr0[13] << 16) | ((uint32_t)ctr0[14] << 8) | ctr0[15];
    size_t blocks = (len + 15) / 16;
    if (blocks && (uint64_t)cc + blocks - 1 > 0xFFFFFFFFu) return -1;    /* would wrap into the IV: refuse */
    if (out != in) memmove(out, in, len);
    RUN(&ctx, ctr0, cc, out, len);
    return 0;
}
void p17a_wipe(void) { volatile uint8_t *p = (volatile uint8_t *)&ctx; size_t i; for (i = 0; i < sizeof ctx; i++) p[i] = 0; }
