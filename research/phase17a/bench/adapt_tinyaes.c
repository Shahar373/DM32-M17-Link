/* SPDX-License-Identifier: MIT -- research adapter for tiny-AES-c (reference point only; not a vetted library) */
#include <string.h>
#include "adapter.h"
#include "aes.h"
static struct AES_ctx ctx;
const size_t p17a_ctx_size = sizeof(struct AES_ctx);
const char *p17a_lib_name(void) { return "tiny-aes-c"; }
int p17a_init(const uint8_t key[32]) { AES_init_ctx(&ctx, key); return 0; }
int p17a_ctr(const uint8_t ctr0[16], const uint8_t *in, uint8_t *out, size_t len)
{
    if (out != in) memmove(out, in, len);
    AES_ctx_set_iv(&ctx, ctr0);
    AES_CTR_xcrypt_buffer(&ctx, out, (size_t)len);
    return 0;
}
void p17a_wipe(void) { volatile uint8_t *p = (volatile uint8_t *)&ctx; size_t i; for (i = 0; i < sizeof ctx; i++) p[i] = 0; }
