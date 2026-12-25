# SPDX-License-Identifier: MIT
"""Field experiment plan and blind Hebrew word recognition scoring (S6). See docs/fp31/s6/FIELD_PROTOCOL.md.

The word list is a PROJECT list of common Hebrew words. It is NOT phonetically balanced and not a standardized
intelligibility test; scores compare runs of this project with each other only.
"""
from __future__ import annotations

import random
import unicodedata
from typing import Iterable, Optional

from .labstats import wilson

CHECKPOINTS_KM = (1, 3, 5, 10, 15, 20)
OPTIONAL_CHECKPOINTS_KM = (25, 30)
LEGS = ("outbound", "return")
LINKS = ("a_to_b", "b_to_a")
CONFIGURATIONS = ("with_pi", "without_pi")
# voice baselines the radios can be set to today, primary first: (codec, fp31.linkmode, role)
BASELINES = (("imbe_4400", "hd_live", "primary"), ("codec2_3200", "m17_3200", "compare"),
             ("codec2_1600", "m17_1600", "compare"))
# research candidates. NOT radio capabilities: nothing here plans a run with them
FUTURE_CANDIDATES = ("mbe_2400", "robust_data", "adaptive_link")

WORDS = (
    "בית", "מים", "שמש", "ירח", "אבן", "עץ", "חול", "רוח", "גשם", "שלג",
    "כביש", "גשר", "הר", "נחל", "שדה", "יער", "חוף", "סלע", "מדבר", "אגם",
    "כלב", "חתול", "סוס", "פרה", "דג", "צפור", "דבורה", "נמלה", "זאב", "שועל",
    "לחם", "חלב", "דבש", "מלח", "סוכר", "תפוח", "ענב", "תמר", "זית", "אורז",
    "שולחן", "כסא", "דלת", "חלון", "מפתח", "מנורה", "ספר", "עט", "שעון", "מראה",
    "אדום", "כחול", "ירוק", "צהוב", "לבן", "שחור", "חום", "כתום", "סגול", "אפור",
    "אחת", "שתיים", "שלוש", "ארבע", "חמש", "שש", "שבע", "שמונה", "תשע", "עשר",
    "צפון", "דרום", "מזרח", "מערב", "ימין", "שמאל", "למעלה", "למטה", "קדימה", "אחורה",
)


def word_list(seed: int, count: int = 20) -> list:
    """A reproducible random list without repeats. The talker reads it; the listener does not see it."""
    if not 0 < count <= len(WORDS):
        raise ValueError(f"count must be 1..{len(WORDS)}")
    return random.Random(seed).sample(list(WORDS), count)


def normalize(word: str) -> str:
    """Spelling-insensitive for marks only: niqqud, punctuation and surrounding space removed; final letters and the
    ktiv male/haser difference of צפור/ציפור are kept tolerant through ``_variants``."""
    w = unicodedata.normalize("NFD", word or "")
    return "".join(c for c in w if unicodedata.category(c)[0] == "L").strip()


def _variants(w: str) -> set:
    return {w, w.replace("יי", "י"), w.replace("וו", "ו"), w.replace("י", ""), w.replace("ו", "")}


def score(sent: Iterable[str], heard: Iterable[Optional[str]]) -> dict:
    """Position by position: ``heard[i]`` is what the listener wrote for word i (empty or missing = not recognized).
    Exact word after normalization, or the same word in another spelling (yod/vav)."""
    sent = list(sent)
    heard = list(heard)
    heard += [None] * (len(sent) - len(heard))
    items, ok = [], 0
    for s, h in zip(sent, heard):
        a, b = normalize(s), normalize(h or "")
        good = bool(b) and (a == b or a in _variants(b) or b in _variants(a))
        ok += good
        items.append({"sent": s, "heard": h or "", "correct": good})
    return {"correct": ok, "total": len(sent), "extra": max(0, len(heard) - len(sent)),
            "rate": wilson(ok, len(sent)), "items": items}


def plan(*, checkpoints=CHECKPOINTS_KM, words_per_run: int = 20, messages_per_run: int = 20,
         positions_per_run: int = 20, seed: int = 20261224, configurations=CONFIGURATIONS,
         baselines=BASELINES) -> list:
    """Every run of the campaign, in a reproducible order. At each stop: one voice run per baseline and direction, the
    order of the baselines rotating from stop to stop so none always goes first, then one data run (text and position,
    which do not depend on the voice codec) per direction. Word lists differ between runs; the listener gets none."""
    runs, n, stop = [], 0, 0
    for conf in configurations:
        for leg in LEGS:
            order = list(checkpoints) if leg == "outbound" else list(reversed(checkpoints))
            for km in order:
                turn = stop % len(baselines)
                stop += 1
                for codec, mode, _role in [*baselines[turn:], *baselines[:turn]]:
                    for link in LINKS:
                        n += 1
                        runs.append({"run": n, "configuration": conf, "leg": leg, "checkpoint_km": km, "link": link,
                                     "traffic": "voice", "codec": codec, "mode": mode, "words_seed": seed + n,
                                     "words": words_per_run, "messages": 0, "positions": 0})
                for link in LINKS:
                    n += 1
                    runs.append({"run": n, "configuration": conf, "leg": leg, "checkpoint_km": km, "link": link,
                                 "traffic": "data", "codec": "", "mode": "", "words_seed": "", "words": 0,
                                 "messages": messages_per_run, "positions": positions_per_run})
    return runs
