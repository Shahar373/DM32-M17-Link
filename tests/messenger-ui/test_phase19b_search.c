/* SPDX-License-Identifier: MIT */
/*
 * Phase 19B.2 Hebrew search (docs/phase19b/HEBREW_SEARCH.md). HOST test of m17l_conv_contains / m17l_conv_match /
 * m17l_conv_search: final letters, niqqud, mixed Hebrew and English, numbers, callsigns, white space, ASCII case,
 * punctuation, multi-line text and Unicode edge cases. The stored text must never change, and search sends nothing.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "m17l_apps.h"
#include "m17l_conv.h"

static int fails, checks;
#define CHECK(c)                                                                                                     \
    do {                                                                                                             \
        checks++;                                                                                                    \
        if (!(c)) {                                                                                                  \
            fails++;                                                                                                 \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c);                                                       \
        }                                                                                                            \
    } while (0)
#define IN(h, n) CHECK(m17l_conv_contains(h, n))
#define OUT(h, n) CHECK(!m17l_conv_contains(h, n))

static uint32_t now = 1000, sends;
static uint32_t f_send(void *c, uint64_t d, uint8_t t, const uint8_t *x, size_t l)
{
    (void)c, (void)d, (void)t, (void)x, (void)l;
    return ++sends;
}
static uint64_t f_own(void *c) { (void)c; uint64_t v = 0; (void)m17l_addr_parse("N0SIM", &v); return v; }
static uint32_t f_now(void *c) { (void)c; return now; }

static void test_finals(void)
{
    /* each final form matches its regular form, both ways */
    IN("שלום", "שלומ");             /* ם typed as מ (search turns the editor's automatic finals off) */
    IN("שלומ", "שלום");
    IN("ארוך", "ארוכ");
    IN("כבר", "ךבר");
    IN("אמן", "אמנ");
    IN("כף", "כפ");
    IN("ארץ", "ארצ");
    IN("קיבלתי את המסמך", "מסמכ");
    IN("בעוד כמה דקות", "כמה");
    IN("שלומם", "מם");
    OUT("שלום", "שלוש");
    OUT("כף", "כס");
    /* a word prefix: the middle form typed matches the final at the word's end */
    IN("אני בדרך", "בדר");
    IN("אני בדרך", "בדרכ");
}

static void test_niqqud(void)
{
    IN("שָׁלוֹם", "שלום");           /* niqqud in the text */
    IN("שלום", "שָׁלוֹם");           /* niqqud in the query */
    IN("בְּרֵאשִׁית", "בראשית");
    IN("תּוֹדָה רַבָּה", "תודה רבה");
    OUT("שָׁלוֹם", "שלוש");
    /* cantillation marks too */
    IN("בְּרֵאשִׁ֖ית", "בראשית");
}

static void test_mixed_numbers_calls(void)
{
    IN("נפגשים ב-08:30 בשער 3", "08:30");
    IN("נפגשים ב-08:30 בשער 3", "בשער 3");
    IN("OK קיבלתי, thanks", "ok קיבלתי");
    IN("OK קיבלתי, thanks", "THANKS");
    IN("שלח ל-4X1ABC את המיקום", "4x1abc");
    IN("שלח ל-4X1ABC את המיקום", "4X1ABC את");
    OUT("שלח ל-4X1ABC", "4X1ABD");
    IN("Meeting at 08:30 (גבעה 3)", "(גבעה");
    IN("Meeting at 08:30 (גבעה 3)", "meeting AT");
    /* digits are not folded with anything */
    OUT("ערוץ 12", "ערוץ 13");
}

static void test_space_punct_lines(void)
{
    IN("אני   בדרך", "אני בדרך");     /* runs of spaces */
    IN("אני בדרך", "אני    בדרך");
    IN("אני\nבדרך", "אני בדרך");      /* a new line is white space */
    IN("שורה ראשונה\n\nשורה שנייה", "ראשונה שורה");
    IN("אני בדרך", "  בדרך  ");       /* the query is trimmed */
    OUT("אני בדרך", "   ");           /* white space alone finds nothing */
    OUT("אני בדרך", "");
    IN("בית־ספר", "בית-ספר");         /* maqaf as a hyphen */
    IN("צה״ל", "צה\"ל");              /* gershayim */
    IN("ג׳ירפה", "ג'ירפה");           /* geresh */
    IN("...בדרך! עוד 5 דקות?", "בדרך!");
    OUT("בדרך", "בדרך!");             /* punctuation is not dropped */
    IN("a b", "a b");            /* no-break space */
}

static void test_unicode_edges(void)
{
    IN("\xE2\x80\x8F" "שלום", "שלום");           /* RLM in front */
    IN("של\xE2\x80\x8Dום", "שלום");               /* zero-width joiner inside */
    IN("👍 תודה ✓", "תודה");                       /* characters outside the font */
    IN("👍 תודה ✓", "👍");
    IN("bad \xFF byte", "byte");                   /* an invalid byte compares as itself */
    IN("bad \xFF byte", "\xFF");
    IN("\xD7", "\xD7");                            /* a cut sequence at the end */
    OUT("abc", "abcd");
    OUT(NULL, "a");
    OUT("a", NULL);
    IN("ÉCOLE", "ÉCOLE");                          /* non-ASCII Latin is not case-folded: exact only */
    OUT("ÉCOLE", "école");
}

static bool f_name(void *ctx, uint64_t addr, char *out, size_t cap)
{
    (void)ctx, (void)addr;
    snprintf(out, cap, "דנה");
    return true;
}

static void test_store_unchanged(void)
{
    static m17l_msgr_t M;
    m17l_msgr_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send, o.own = f_own, o.now_ms = f_now;
    m17l_msgr_init(&M, &o, NULL);
    uint64_t abc = 0;
    (void)m17l_addr_parse("4X1ABC", &abc);
    const char *texts[] = { "שָׁלוֹם לכולם", "אני בדרך", "Meeting 08:30", "קיבלתי את המסמך" };
    for (unsigned i = 0; i < 4; i++) {
        now += 1000;
        m17l_msgr_rx_sms(&M, abc, f_own(NULL), texts[i]);
    }
    static char before[M17L_MSGR_INBOX][M17L_MSGR_TEXT + 1];
    for (unsigned i = 0; i < M.n_inbox; i++)
        strcpy(before[i], M.inbox[i].text);
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(m17l_conv_search(&M, "שלום", NULL, NULL, rows) == 1);
    CHECK(m17l_conv_search(&M, "מסמכ", NULL, NULL, rows) == 1);
    CHECK(m17l_conv_search(&M, "בדרכ", NULL, NULL, rows) == 1);
    CHECK(m17l_conv_search(&M, "MEETING", NULL, NULL, rows) == 1);
    CHECK(m17l_conv_search(&M, "4x1", NULL, NULL, rows) == 4);     /* the callsign of every message */
    CHECK(m17l_conv_search(&M, "דנה", f_name, NULL, rows) == 4);   /* the contact's Hebrew name */
    CHECK(m17l_conv_search(&M, "זזז", NULL, NULL, rows) == 0);
    for (unsigned i = 0; i < M.n_inbox; i++)
        CHECK(strcmp(before[i], M.inbox[i].text) == 0);              /* the stored text is unchanged */
    CHECK(sends == 0 && M.unread == 4);                               /* searching reads nothing as read */
}

int main(void)
{
    test_finals();
    test_niqqud();
    test_mixed_numbers_calls();
    test_space_punct_lines();
    test_unicode_edges();
    test_store_unchanged();
    printf("phase19b search: %d checks, %d failed\n", checks, fails);
    return fails != 0;
}
