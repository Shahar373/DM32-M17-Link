/* SPDX-License-Identifier: MIT -- research adapter for wolfCrypt (wc_AesCtrEncrypt). Not a recommendation: GPL-3.0 */
#include <string.h>
#include "adapter.h"
#include <wolfssl/wolfcrypt/settings.h>
#include <wolfssl/wolfcrypt/aes.h>
static Aes ctx;
const size_t p17a_ctx_size = sizeof(Aes);
const char *p17a_lib_name(void) { return "wolfcrypt-5.9.4" P17A_VARIANT; }
static int inited;
int p17a_init(const uint8_t key[32])
{
    static const uint8_t zero[16];
    if (!inited) { if (wc_AesInit(&ctx, NULL, INVALID_DEVID) != 0) return -1; inited = 1; }
    return wc_AesSetKeyDirect(&ctx, key, 32, zero, AES_ENCRYPTION);
}
int p17a_ctr(const uint8_t ctr0[16], const uint8_t *in, uint8_t *out, size_t len)
{
    int r = wc_AesSetIV(&ctx, ctr0);            /* resets the CTR position */
    if (r) return r;
    ctx.left = 0;
    return wc_AesCtrEncrypt(&ctx, out, in, (word32)len);
}
void p17a_wipe(void) { wc_AesFree(&ctx); inited = 0; }
