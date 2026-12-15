/* SPDX-License-Identifier: MIT -- research adapter for Mbed TLS 3.6 (mbedtls_aes_crypt_ctr) */
#include <string.h>
#include "adapter.h"
#include "mbedtls/aes.h"
#include "mbedtls/platform_util.h"
static mbedtls_aes_context ctx;
const size_t p17a_ctx_size = sizeof(mbedtls_aes_context);
const char *p17a_lib_name(void) { return "mbedtls-3.6.8" P17A_VARIANT; }
int p17a_init(const uint8_t key[32]) { mbedtls_aes_init(&ctx); return mbedtls_aes_setkey_enc(&ctx, key, 256); }
int p17a_ctr(const uint8_t ctr0[16], const uint8_t *in, uint8_t *out, size_t len)
{
    unsigned char nc[16], sb[16]; size_t off = 0; int r;
    memcpy(nc, ctr0, 16);
    r = mbedtls_aes_crypt_ctr(&ctx, len, &off, nc, sb, in, out);
    mbedtls_platform_zeroize(sb, sizeof sb);
    return r;
}
void p17a_wipe(void) { mbedtls_aes_free(&ctx); }
