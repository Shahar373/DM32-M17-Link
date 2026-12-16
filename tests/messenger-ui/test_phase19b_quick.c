/* SPDX-License-Identifier: MIT */
/*
 * Phase 19B.3 quick replies (docs/phase19b/QUICK_REPLIES.md). HOST test of the manager's model: user-defined replies,
 * duplicate, delete, reorder (up, down), favorites that follow a reply's stable id, Hebrew and English texts, empty
 * slots, the byte limit and invalid text. Nothing here may hand a packet to the radio: choosing a quick reply only
 * fills Write, and Send there is the operator's confirmation (checked in the simulator flows).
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

static uint32_t sends;
static uint32_t f_send(void *c, uint64_t d, uint8_t t, const uint8_t *x, size_t l)
{
    (void)c, (void)d, (void)t, (void)x, (void)l;
    return ++sends;
}
static uint64_t f_own(void *c) { (void)c; uint64_t v = 0; (void)m17l_addr_parse("N0SIM", &v); return v; }
static uint32_t f_now(void *c) { (void)c; return 5000; }

static m17l_msgr_t M;
static m17l_conv_state_t S;

static void reset(void)
{
    m17l_msgr_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send, o.own = f_own, o.now_ms = f_now;
    m17l_msgr_init(&M, &o, NULL);
    m17l_conv_state_init(&S);
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
        (void)m17l_msgr_set_quick(&M, i, "");
}

/* the owner's suggested set (docs/phase19b/QUICK_REPLIES.md), Hebrew and its English */
static const char *const HE[] = { "קיבלתי", "תודה", "אני בדרך", "אגיע בעוד כמה דקות", "תתקשר אליי", "הכול בסדר",
                                  "אני זמין", "אני לא זמין", "אחזור אליך בהמשך", "הודעה התקבלה" };
static const char *const EN[] = { "Received", "Thank you", "On my way", "Arriving in a few minutes", "Please call me",
                                  "All is well", "I am available", "I am not available", "I will get back to you",
                                  "Message received" };

static void test_examples_fit(void)
{
    unsigned fit_he = 0, fit_en = 0;
    for (unsigned i = 0; i < 10; i++) {
        size_t nh = strlen(HE[i]), ne = strlen(EN[i]);
        m17l_qtext_t ch = m17l_conv_quick_check(HE[i]), ce = m17l_conv_quick_check(EN[i]);
        CHECK(ch == (nh <= M17L_MSGR_QUICK_LEN ? M17L_QT_OK : M17L_QT_TOO_LONG));
        CHECK(ce == (ne <= M17L_MSGR_QUICK_LEN ? M17L_QT_OK : M17L_QT_TOO_LONG));
        fit_he += ch == M17L_QT_OK;
        fit_en += ce == M17L_QT_OK;
        printf("  %-2u %2zu B %-4s | %2zu B %-4s %s\n", i + 1, nh, ch == M17L_QT_OK ? "fits" : "LONG", ne,
               ce == M17L_QT_OK ? "fits" : "LONG", EN[i]);
    }
    printf("quick replies of %u bytes: %u/10 Hebrew and %u/10 English examples fit\n", M17L_MSGR_QUICK_LEN, fit_he,
           fit_en);
    if (M17L_MSGR_QUICK_LEN == 24)
        CHECK(fit_he == 8 && fit_en == 9);    /* the lean store (24 B): measured, see QUICK_REPLIES.md */
    else
        CHECK(fit_he == 10 && fit_en == 10);  /* the long store (48 B) */
}

static void test_checks(void)
{
    CHECK(m17l_conv_quick_check(NULL) == M17L_QT_EMPTY);
    CHECK(m17l_conv_quick_check("") == M17L_QT_EMPTY);
    CHECK(m17l_conv_quick_check("   ") == M17L_QT_EMPTY);
    CHECK(m17l_conv_quick_check("OK") == M17L_QT_OK);
    CHECK(m17l_conv_quick_check("line\nbreak") == M17L_QT_INVALID);       /* control characters */
    CHECK(m17l_conv_quick_check("bad \xFF") == M17L_QT_INVALID);          /* not UTF-8 */
    CHECK(m17l_conv_quick_check("\xE2\x80\x8F" "שלום") == M17L_QT_INVALID); /* a bidi control */
    char big[M17L_MSGR_QUICK_LEN + 2];
    memset(big, 'x', sizeof big - 1);
    big[sizeof big - 1] = '\0';
    CHECK(m17l_conv_quick_check(big) == M17L_QT_TOO_LONG);
    big[M17L_MSGR_QUICK_LEN] = '\0';
    CHECK(m17l_conv_quick_check(big) == M17L_QT_OK);                      /* exactly the limit */
    /* the store refuses what the check refuses, and keeps the slot unchanged */
    reset();
    CHECK(m17l_conv_quick_add(&M, "שלום") == 0);
    CHECK(!m17l_msgr_set_quick(&M, 0, "bad \xFF") && strcmp(M.quick[0], "שלום") == 0);
    CHECK(m17l_conv_quick_add(&M, "line\nbreak") < 0 && m17l_conv_quick_used(&M) == 1);
}

static void test_dup_move(void)
{
    reset();
    CHECK(m17l_conv_quick_add(&M, "קיבלתי") == 0);
    CHECK(m17l_conv_quick_add(&M, "On my way") == 1);
    CHECK(m17l_conv_quick_add(&M, "תודה") == 2);
    uint8_t id0 = m17l_msgr_quick_id(&M, 0);
    CHECK(m17l_conv_set_qfav(&S, id0, true));
    /* duplicate the first: the copy right below it, its own id, not a favorite */
    CHECK(m17l_conv_quick_dup(&M, 0) == 1);
    CHECK(strcmp(M.quick[0], "קיבלתי") == 0 && strcmp(M.quick[1], "קיבלתי") == 0 && strcmp(M.quick[2], "On my way") == 0);
    CHECK(m17l_msgr_quick_id(&M, 1) != id0 && m17l_conv_qfav(&S, id0) && !m17l_conv_qfav(&S, m17l_msgr_quick_id(&M, 1)));
    /* an empty slot cannot be duplicated */
    CHECK(m17l_conv_quick_dup(&M, 6) < 0);
    /* down: the favorite moves with its id */
    CHECK(m17l_conv_quick_move_down(&M, 0) && m17l_msgr_quick_id(&M, 1) == id0 && m17l_conv_qfav(&S, id0));
    CHECK(!m17l_conv_quick_move_down(&M, 3));                    /* the last reply */
    CHECK(!m17l_conv_quick_move_down(&M, M17L_MSGR_QUICK - 1u));
    /* favorites first in the manager's order */
    uint8_t order[M17L_MSGR_QUICK];
    CHECK(m17l_conv_quick_order(&M, &S, order) == 4 && order[0] == 1);
    /* a gap (a deleted middle slot is closed up by the store): duplicate still lands below its original */
    CHECK(m17l_conv_quick_delete(&M, &S, 0));
    CHECK(m17l_conv_quick_used(&M) == 3 && m17l_msgr_quick_id(&M, 0) == id0);
    /* full: duplicate refused, nothing changes */
    while (m17l_conv_quick_free(&M) >= 0)
        CHECK(m17l_conv_quick_add(&M, "Copy") >= 0);
    char before[M17L_MSGR_QUICK][M17L_MSGR_QUICK_LEN + 1];
    memcpy(before, M.quick, sizeof before);
    CHECK(m17l_conv_quick_dup(&M, 0) < 0 && memcmp(before, M.quick, sizeof before) == 0);
    /* the saved image still loads after duplicate, move and delete */
    static uint8_t img[M17L_MSGR_IMG_MAX];
    size_t n = m17l_msgr_save(&M, img, sizeof img);
    static m17l_msgr_t R;
    m17l_msgr_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send, o.own = f_own, o.now_ms = f_now;
    m17l_msgr_init(&R, &o, NULL);
    CHECK(n > 0 && m17l_msgr_load(&R, img, n));
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)       /* texts and ids (bytes after the NUL are not compared) */
        CHECK(strcmp(R.quick[i], M.quick[i]) == 0 && R.quick_id[i] == M.quick_id[i]);
    CHECK(sends == 0);
}

static void test_hebrew_english_slots(void)
{
    reset();
    unsigned added = 0, fit = 0;
    for (unsigned i = 0; i < 10; i++)
        if (m17l_conv_quick_check(HE[i]) == M17L_QT_OK) {
            fit++;
            added += m17l_conv_quick_add(&M, HE[i]) >= 0;
        }
    unsigned want = fit < M17L_MSGR_QUICK ? fit : M17L_MSGR_QUICK;
    CHECK(added == want);
    CHECK(m17l_conv_quick_free(&M) == (want < M17L_MSGR_QUICK ? (int)want : -1));
    for (unsigned i = 0; i < added; i++)
        CHECK(m17l_msgr_quick_id(&M, i) != 0);
    CHECK(sends == 0);
}

int main(void)
{
    test_examples_fit();
    test_checks();
    test_dup_move();
    test_hebrew_english_slots();
    printf("phase19b quick replies: %d checks, %d failed\n", checks, fails);
    return fails != 0;
}
