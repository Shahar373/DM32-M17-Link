/* SPDX-License-Identifier: MIT */
/* Section 53 m17_diag_atest against the Audio Test's telemetry (Phase 22C, IR-22C-3). HOST, SYNTHETIC; no radio.
 *
 * Built two ways by run.sh:
 *   - alone: a stand-in kv source gives the 22 documented keys at their widest values, then hostile input (unknown
 *     keys, long or unprintable values, repeats, NULLs); checks the section stays under the reply limit and keeps
 *     exactly the documented keys
 *   - with -DWITH_ATEST and the Audio Test's own m17l_atest.c (from PR #17, M17L_ATEST_LEVEL=1, which needs no codec):
 *     its m17l_atest_kv() feeds m17l_diag_atest_kv() directly, the way the radio calls it; checks all 22 keys pass
 */
#include <stdio.h>
#include <string.h>
#include "m17link/m17link_devdiag.h"
#ifdef WITH_ATEST
#include "m17l_atest.h"
#endif

#define REPLY_MAX 1024u
#define SECTION_LINE 22u	/* the debug link's "section=..." and "ms=..." lines, at most */

static int checks, failures;
#define CHECK(c) do { checks++; if (!(c)) { failures++; fprintf(stderr, "FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

static unsigned count_prefix(const char *buf, const char *pre)
{
	unsigned n = 0;
	size_t l = strlen(pre);
	for (const char *p = buf; *p; ) {
		if (strncmp(p, pre, l) == 0)
			n++;
		const char *e = strchr(p, '\n');
		if (e == NULL)
			break;
		p = e + 1;
	}
	return n;
}

static const char *const KEYS[22] = {
	"version", "level", "state", "mode", "play", "source", "last_error", "pool_bytes", "pool_used", "codec_last_us",
	"codec_max_us", "codec_avg_us", "saturated", "out_clipped", "underruns", "overruns", "blocks", "sessions",
	"cycles", "errors", "rec_ms", "cap_ms",
};
/* The widest value each key can have: the longest name for the named ones, 10 digits for the counters */
static const char *widest(unsigned i)
{
	switch (i) {
	case 2: return "processing";
	case 3: return "pcm16";
	case 4: return "original";
	case 5: return "test_signal";
	case 6: return "no_session";
	case 0: case 1: return "255";
	case 20: case 21: return "65535";
	default: return "4294967295";
	}
}

static size_t run_widest(char *buf, size_t cap, m17l_diag_atest_out_t *o, int *full)
{
	dl_text_t t;
	dl_text_init(&t, buf, cap);
	m17l_diag_atest_begin(o, &t, 4294967294u);
	for (unsigned i = 0; i < 22; i++) {
		char k[40];
		snprintf(k, sizeof k, "atest.%s", KEYS[i]);
		m17l_diag_atest_kv(o, k, widest(i));
	}
	m17l_diag_atest_end(o);
	*full = t.full;
	return t.len;
}

static void test_widest_and_hostile(void)
{
	static char buf[REPLY_MAX];
	m17l_diag_atest_out_t o;
	int full;
	size_t n = run_widest(buf, sizeof buf - SECTION_LINE, &o, &full);
	buf[n] = '\0';
	CHECK(!full);
	CHECK(o.kept == 22 && o.dropped == 0);
	CHECK(count_prefix(buf, "atest.") == 22);
	CHECK(strstr(buf, "dat.keys=22\n") != NULL);
	printf("{\"kind\":\"SYNTHETIC/HOST\",\"widest_atest_bytes\":%zu,\"reply_max\":%u}\n", n, REPLY_MAX);
	CHECK(n + SECTION_LINE <= REPLY_MAX);

	dl_text_t t;
	dl_text_init(&t, buf, sizeof buf);
	m17l_diag_atest_begin(&o, &t, 1);
	m17l_diag_atest_kv(&o, "atest.state", "idle");
	m17l_diag_atest_kv(&o, "atest.state", "error");		/* a repeat: dropped */
	m17l_diag_atest_kv(&o, "atest.pcm", "1");			/* not a documented key */
	m17l_diag_atest_kv(&o, "mem.0x20000000", "deadbeef");	/* not atest */
	m17l_diag_atest_kv(&o, "atest.blocks", "1234567890123");	/* too long */
	m17l_diag_atest_kv(&o, "atest.mode", "x=y");		/* unprintable for a value */
	m17l_diag_atest_kv(&o, "atest.source", "");		/* empty */
	m17l_diag_atest_kv(&o, "atest.level", "Lvl\n2");	/* a line break */
	m17l_diag_atest_kv(&o, NULL, "1");
	m17l_diag_atest_kv(&o, "atest.cycles", NULL);
	m17l_diag_atest_kv(NULL, "atest.cycles", "1");		/* no context: ignored, no crash */
	m17l_diag_atest_end(&o);
	buf[t.len] = '\0';
	CHECK(o.kept == 1);
	CHECK(o.dropped == 9);
	CHECK(count_prefix(buf, "atest.") == 1);
	CHECK(strstr(buf, "atest.state=idle\n") != NULL);
	CHECK(strstr(buf, "mem.") == NULL && strstr(buf, "deadbeef") == NULL);
	CHECK(strstr(buf, "dat.dropped=9\n") != NULL);

	/* a reply buffer too small: lines are dropped whole, never cut */
	static char small[200];
	n = run_widest(small, sizeof small, &o, &full);
	CHECK(full);
	CHECK(n == 0 || small[n - 1] == '\n');
}

#ifdef WITH_ATEST
static void test_real_atest(void)
{
	static char buf[REPLY_MAX];
	static m17l_atest_t at;		/* zero: as at boot, before the screen is entered */
	m17l_diag_atest_out_t o;
	dl_text_t t;
	dl_text_init(&t, buf, sizeof buf - SECTION_LINE);
	m17l_diag_atest_begin(&o, &t, 7);
	m17l_atest_kv(&at, m17l_diag_atest_kv, &o);	/* the radio's call: ui_m17a_atest_kv(m17l_diag_atest_kv, &out) */
	m17l_diag_atest_end(&o);
	buf[t.len] = '\0';
	CHECK(!t.full);
	CHECK(o.kept == 22);
	CHECK(o.dropped == 0);
	CHECK(count_prefix(buf, "atest.") == 22);
	for (unsigned i = 0; i < 22; i++) {
		char k[40];
		snprintf(k, sizeof k, "\natest.%s=", KEYS[i]);
		CHECK(strstr(buf, k) != NULL);
	}
	CHECK(strstr(buf, "atest.version=1\n") != NULL);
	CHECK(strstr(buf, "atest.state=disabled\n") != NULL);
	printf("{\"kind\":\"SYNTHETIC/HOST\",\"atest_source\":\"PR #17 m17l_atest.c level %d\",\"keys\":%u,"
	       "\"bytes\":%zu}\n", M17L_ATEST_LEVEL, (unsigned)o.kept, t.len);
	fputs(buf, stdout);
}
#endif

int main(void)
{
	test_widest_and_hostile();
#ifdef WITH_ATEST
	test_real_atest();
#endif
	printf("{\"checks\":%d,\"failures\":%d}\n", checks, failures);
	return failures != 0;
}
