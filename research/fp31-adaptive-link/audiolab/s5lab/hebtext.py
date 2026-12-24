# SPDX-License-Identifier: MIT
"""Hebrew answers against the text that was said. The spelling rules are fixed here, before any answer is seen (RULES is stored with every result)."""
from __future__ import annotations

import re
import unicodedata

RULES = "he-norm-1"
FINAL = str.maketrans("ךםןףץ", "כמנפצ")
# a digit is the same answer as the number word, in either gender
NUM = {"0": "אפס", "1": "אחת אחד", "2": "שתיימ שניימ שתי שני", "3": "שלוש שלושה", "4": "ארבע ארבעה", "5": "חמש חמישה", "6": "שש שישה",
       "7": "שבע שבעה", "8": "שמונה", "9": "תשע תשעה", "10": "עשר עשרה"}
NUM = {k: v.split() for k, v in NUM.items()}
# letters that sound the same to most speakers: a difference only in these is a spelling question, not a hearing error
SOUND = str.maketrans("טקעכ", "תכאכ")


def words(text):
    """Text -> words: niqqud off, hyphens and punctuation split words, geresh and gershayim dropped, final letters plain, Latin lower case."""
    t = unicodedata.normalize("NFKD", str(text)).replace("\u05be", " ")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"(?<=\w)['\"׳״`’”](?=\w)|(?<=[א-ת])['׳’]", "", t)
    return re.sub(r"[^0-9a-zא-ת]+", " ", t.translate(FINAL)).split()


def _double(w):
    return w.replace("וו", "ו").replace("יי", "י")


def _loose(w):
    """Vowel letters inside the word off; the first and the last letter stay, since an ending (שלוש / שלושה, ספר / ספרי) can be heard."""
    s = w.translate(SOUND)
    return s if len(s) < 3 else s[0] + re.sub("[ויא]", "", s[1:-1]) + ("ה" if s[-1] == "א" else s[-1])


def compare(ref, ans):
    """2 the same word under the rules; 1 a spelling question for a person to decide (vowel letters, letters that sound alike); 0 another word."""
    if ref == ans or _double(ref) == _double(ans) or ref in NUM.get(ans, ()) or ans in NUM.get(ref, ()):
        return 2
    return 1 if len(ref) > 1 and _loose(ref) == _loose(ans) and _loose(ref) else 0


def score(ref, ans):
    """Words in order (longest match). -> dict(words, correct, review, heard=[[ref word, answered word or '', 0..2], ...])"""
    r, a = words(ref), words(ans or "")
    t = [[(0, 0)] * (len(a) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) - 1, -1, -1):
        for j in range(len(a) - 1, -1, -1):
            c = compare(r[i], a[j])
            here = t[i + 1][j + 1]
            t[i][j] = max((here[0] + (c == 2), here[1] + (c == 1)), t[i + 1][j], t[i][j + 1], key=lambda v: (v[0] * 2 + v[1], v[0]))
    out, i, j = [], 0, 0
    while i < len(r):
        c = compare(r[i], a[j]) if j < len(a) else 0
        v = lambda p: (p[0] * 2 + p[1], p[0])      # noqa: E731
        if c and v(t[i][j]) == v((t[i + 1][j + 1][0] + (c == 2), t[i + 1][j + 1][1] + (c == 1))):
            out.append([r[i], a[j], c])
            i, j = i + 1, j + 1
        elif j < len(a) and t[i][j] == t[i][j + 1]:
            j += 1
        else:
            out.append([r[i], "", 0])
            i += 1
    return {"words": len(r), "correct": t[0][0][0], "review": t[0][0][1], "heard": out, "rules": RULES}
