# SPDX-License-Identifier: MIT
"""A small Unicode Bidirectional Algorithm (UAX #9) subset for Hebrew + Latin + digits on a radio display.

Reference implementation for the DM32 Hebrew renderer (docs/architecture/HEBREW_SUPPORT.md): it is written to be
ported line by line to C (no recursion, fixed tables, one pass per rule, O(n) memory). Text is kept in logical order
everywhere (storage, the air, the KISS link); only the display line is reordered.

Supported: paragraph direction from the first strong character (P2/P3) or forced; strong L and R (Hebrew, also
Arabic letters as R); European numbers with their separators and terminators (W2-W7); neutrals and whitespace
(N1/N2) with paired brackets (N0); implicit levels (I1/I2); reordering (L2) with bracket mirroring (L4). Not supported, by design: explicit
embeddings and isolates (LRE/RLE/LRI/RLI/PDF/PDI), Arabic shaping, combining marks reordering (Hebrew points are
kept with their base letter because they are NSM and follow it, W1).

Line breaking must happen on the logical text first, then each line is reordered (``visual_lines``).
"""
from __future__ import annotations

import unicodedata

OPENING = {"(": ")", "[": "]", "{": "}"}
CLOSING = {")", "]", "}"}
MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{", "<": ">", ">": "<", "«": "»", "»": "«"}


def _cls(ch: str) -> str:
    c = unicodedata.bidirectional(ch)
    if c in ("R", "AL"):
        return "R"
    if c in ("L",):
        return "L"
    if c in ("EN", "AN"):
        return "EN"
    if c in ("ES", "CS"):
        return c
    if c == "ET":
        return "ET"
    if c == "NSM":
        return "NSM"
    if c in ("B", "S"):
        return "S"
    if c == "WS":
        return "WS"
    return "ON"                                         # other neutrals; explicit formatting codes are ignored


def paragraph_level(text: str) -> int:
    for ch in text:
        c = _cls(ch)
        if c == "R":
            return 1
        if c == "L":
            return 0
    return 0


def levels(text: str, base: int | None = None) -> list[int]:
    """Resolved embedding level of every character (0/1/2)."""
    n = len(text)
    if base is None:
        base = paragraph_level(text)
    e = "R" if base else "L"
    t = [_cls(ch) for ch in text]
    # W1: NSM takes the type of the previous character (sos at start)
    prev = e
    for i in range(n):
        if t[i] == "NSM":
            t[i] = prev
        prev = t[i]
    # W2 is a no-op without AL/AN; W3 likewise.
    # W4: a single ES between two EN, a single CS between two EN -> EN
    for i in range(1, n - 1):
        if t[i] in ("ES", "CS") and t[i - 1] == "EN" and t[i + 1] == "EN":
            t[i] = "EN"
    # W5: a sequence of ET adjacent to EN -> EN
    i = 0
    while i < n:
        if t[i] == "ET":
            j = i
            while j < n and t[j] == "ET":
                j += 1
            if (i > 0 and t[i - 1] == "EN") or (j < n and t[j] == "EN"):
                for k in range(i, j):
                    t[k] = "EN"
            i = j
        else:
            i += 1
    # W6: remaining separators and terminators -> ON
    for i in range(n):
        if t[i] in ("ES", "CS", "ET"):
            t[i] = "ON"
    # W7: EN preceded (back to sos) by strong L -> L
    last = e
    for i in range(n):
        if t[i] in ("L", "R"):
            last = t[i]
        elif t[i] == "EN" and last == "L":
            t[i] = "L"
    # N0: paired brackets (BD16: ( ) [ ] { }, a stack of 63) take the direction of the strong text inside them; when
    # only the other direction is inside, the context before the opening bracket decides (EN counts as R)
    def strong0(x: str) -> str | None:
        return "R" if x in ("R", "EN") else "L" if x == "L" else None
    pairs = []
    stack: list[tuple[str, int]] = []
    for i in range(n):
        if t[i] != "ON":
            continue
        ch = text[i]
        if ch in OPENING:
            if len(stack) == 63:
                break
            stack.append((OPENING[ch], i))
        elif ch in CLOSING:
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == ch:
                    pairs.append((stack[k][1], i))
                    del stack[k:]
                    break
    for o, c in sorted(pairs):
        inside = {strong0(t[k]) for k in range(o + 1, c)} - {None}
        if e in inside:
            res = e
        elif inside:
            before = e
            for k in range(o - 1, -1, -1):
                if strong0(t[k]) is not None:
                    before = strong0(t[k])
                    break
            res = before if before != e else e
        else:
            continue
        t[o] = t[c] = res
        for k in (o, c):                                # NSM after a bracket follows its new type (W1 gave it ON)
            j = k + 1
            while j < n and unicodedata.bidirectional(text[j]) == "NSM":
                t[j] = res
                j += 1
    # N1/N2: runs of neutrals between strong types (EN counts as R) take that type, else the embedding direction
    def strong(x: str) -> str | None:
        return "R" if x in ("R", "EN") else "L" if x == "L" else None
    i = 0
    while i < n:
        if strong(t[i]) is None:
            j = i
            while j < n and strong(t[j]) is None:
                j += 1
            before = strong(t[i - 1]) if i > 0 else e
            after = strong(t[j]) if j < n else e
            res = before if before == after else e
            for k in range(i, j):
                t[k] = res
            i = j
        else:
            i += 1
    # I1/I2
    out = []
    for x in t:
        if base == 0:
            out.append(1 if x == "R" else 2 if x == "EN" else 0)
        else:
            out.append(2 if x in ("L", "EN") else 1)
    # L1: trailing whitespace and segment separators go to the paragraph level
    for i in range(n - 1, -1, -1):
        if unicodedata.bidirectional(text[i]) in ("WS", "S", "B"):
            out[i] = base
        else:
            break
    return out


def visual(text: str, base: int | None = None) -> str:
    """One line in display order (left to right), brackets mirrored where they end up right-to-left."""
    if not text:
        return text
    lv = levels(text, base)
    idx = list(range(len(text)))
    for level in range(max(lv), 0, -1):            # L2: reverse every run at or above each level, highest first
        i = 0
        while i < len(idx):
            if lv[idx[i]] >= level:
                j = i
                while j < len(idx) and lv[idx[j]] >= level:
                    j += 1
                idx[i:j] = idx[i:j][::-1]
                i = j
            else:
                i += 1
    return "".join(MIRROR.get(text[k], text[k]) if lv[k] % 2 else text[k] for k in idx)


def wrap(text: str, width: int, measure=len) -> list[str]:
    """Greedy word wrap on the LOGICAL text (measure returns a width in the same unit as width)."""
    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            cand = word if not cur else cur + " " + word
            if measure(cand) <= width or not cur:
                while measure(cand) > width and len(cand) > 1:      # a single over-long word: hard break
                    k = len(cand)
                    while k > 1 and measure(cand[:k]) > width:
                        k -= 1
                    lines.append(cand[:k])
                    cand = cand[k:]
                cur = cand
            else:
                lines.append(cur)
                cur = word
                while measure(cur) > width and len(cur) > 1:        # an over-long word after another word
                    k = len(cur)
                    while k > 1 and measure(cur[:k]) > width:
                        k -= 1
                    lines.append(cur[:k])
                    cur = cur[k:]
        lines.append(cur)
    return lines


def visual_lines(text: str, width: int, measure=len, base: int | None = None) -> list[tuple[str, int]]:
    """Wrap logically, then reorder each line. Returns (visual line, paragraph level) pairs: level 1 lines are
    right-aligned on screen."""
    out = []
    for para in text.split("\n"):
        lvl = paragraph_level(para) if base is None else base
        for line in wrap(para, width, measure):
            out.append((visual(line, lvl), lvl))
    return out
