/* SPDX-License-Identifier: MIT
 * Phase 17A research benchmark: a thin, library-neutral AES-256-CTR adapter.
 * RESEARCH ONLY. Not a protocol, not a packet format, never linked into firmware.
 * The counter block is the NIST SP 800-38A one: 128 bits, incremented as a big-endian integer.
 * BearSSL's CTR API takes a 96-bit IV and a 32-bit block counter; its adapter maps the low 32 bits
 * and refuses (returns -1) a request that would carry into the upper 96 bits. */
#ifndef P17A_ADAPTER_H
#define P17A_ADAPTER_H
#include <stddef.h>
#include <stdint.h>
const char *p17a_lib_name(void);
int p17a_init(const uint8_t key[32]);                          /* key schedule (expanded key in a static context) */
int p17a_ctr(const uint8_t ctr0[16], const uint8_t *in, uint8_t *out, size_t len); /* one message from counter ctr0 */
void p17a_wipe(void);                                          /* zeroize the context */
extern const size_t p17a_ctx_size;                             /* bytes of the static context */
#endif
