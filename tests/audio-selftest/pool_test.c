// SPDX-License-Identifier: MIT
// The shared RAM block (firmware/apps/m17l_pool.c) and the Audio Test as one of its owners
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "m17l_atest.h"
#include "m17l_pool.h"

static int bad;
#define CHECK(c) do { if (!(c)) { printf("%d: %s\n", __LINE__, #c); bad++; } } while (0)

static int acquire(void *c, bool mic) { (void)c; (void)mic; return 0; }
static void release(void *c) { (void)c; }
static bool active(void *c) { (void)c; return false; }
static int refused(void *c) { (void)c; return 0; }
static uint32_t now(void *c) { (void)c; return 0; }

int main(void)
{
	// exclusive, sized, aligned, wiped
	CHECK(m17l_pool_claim(M17L_POOL_FREE, 1) == NULL);
	CHECK(m17l_pool_claim(M17L_POOL_HD_DATA, M17L_SHARED_POOL + 1u) == NULL && m17l_pool_owner() == M17L_POOL_FREE);
	uint8_t *p = m17l_pool_claim(M17L_POOL_HD_DATA, 5394);
	CHECK(p != NULL && ((uintptr_t)p & 7u) == 0 && m17l_pool_owner() == M17L_POOL_HD_DATA);
	CHECK(m17l_pool_claim(M17L_POOL_AUDIO_TEST, 1) == NULL && m17l_pool_claim(M17L_POOL_HD_DATA, 1) == NULL);
	memset(p, 0xA5, M17L_SHARED_POOL);
	m17l_pool_release(M17L_POOL_AUDIO_TEST);	// not its owner
	CHECK(m17l_pool_owner() == M17L_POOL_HD_DATA && p[0] == 0xA5);

	// the Audio Test: refused while HD DATA has the block, and every call on it is then harmless
	static m17l_atest_t at;
	static m17l_atest_ops_t ops;
	ops.acquire = acquire; ops.release = release; ops.active = active; ops.refused = refused; ops.now_ms = now;
	CHECK(m17l_atest_enter(&at, &ops) == -(int)M17L_AT_E_NO_MEMORY);
	CHECK(m17l_atest_record(&at, M17L_AT_KIND_ALAW, M17L_AT_SRC_TEST) < 0 && m17l_atest_clear(&at) < 0);
	m17l_atest_cancel(&at);
	m17l_atest_tick(&at);
	m17l_atest_leave(&at);
	CHECK(m17l_pool_owner() == M17L_POOL_HD_DATA && p[M17L_SHARED_POOL - 1u] == 0xA5);
	m17l_pool_release(M17L_POOL_HD_DATA);

	// free again: the Audio Test gets it wiped, keeps it through a second enter, and gives it back wiped
	int left = 0;
	for (unsigned i = 0; i < M17L_SHARED_POOL; i++)
		left += p[i] != 0;
	CHECK(left == 0 && m17l_pool_owner() == M17L_POOL_FREE);
	CHECK(m17l_atest_enter(&at, &ops) == 0 && m17l_pool_owner() == M17L_POOL_AUDIO_TEST);
	CHECK(m17l_atest_enter(&at, &ops) == 0 && m17l_pool_owner() == M17L_POOL_AUDIO_TEST);
	CHECK(m17l_pool_claim(M17L_POOL_HD_DATA, 1) == NULL);
	CHECK(m17l_atest_record(&at, M17L_AT_KIND_ALAW, M17L_AT_SRC_TEST) == 0);
	m17l_atest_cancel(&at);
	memset(p, 0x5A, M17L_ATEST_POOL);
	m17l_atest_leave(&at);
	m17l_atest_leave(&at);
	CHECK(m17l_pool_owner() == M17L_POOL_FREE);
	CHECK(m17l_pool_claim(M17L_POOL_HD_DATA, M17L_SHARED_POOL) == p);
	for (unsigned i = 0; i < M17L_SHARED_POOL; i++)
		left += p[i] != 0;
	CHECK(left == 0);
	printf("m17l_pool: %s\n", bad ? "FAILED" : "ok");
	return bad != 0;
}
