# SPDX-License-Identifier: MIT
"""Redaction for anything that leaves the process as text: diagnostics bundles, the Logs page, error details.

Defence in depth: the components never put secrets in their messages, but a stack trace, a URL or a configuration
dump might. Patterns: Telegram bot tokens (and the /bot<token>/ URL form), M17Link gateway tokens (m17gw_...), home
station tokens (m17hs_...), Authorization headers, and key = value pairs whose key names a secret.
"""
from __future__ import annotations

import re

_PATTERNS = [
    (re.compile(r"bot\d{5,}:[A-Za-z0-9_-]{20,}"), "bot<redacted>"),
    (re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{30,}\b"), "<telegram-token-redacted>"),
    (re.compile(r"m17gw_[A-Za-z0-9]{4,16}_[A-Za-z0-9_-]+"), "m17gw_<redacted>"),    # no word boundary: also inside a URL
    (re.compile(r"m17hs_[A-Za-z0-9]{4,16}_[A-Za-z0-9_-]+"), "m17hs_<redacted>"),
    (re.compile(r"(?i)(authorization\s*[:=]\s*)(bearer\s+)?\S+"), r"\1<redacted>"),
    (re.compile(r"(?i)\b(token|password|passwd|secret|api[_-]?key)(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|\S+)"),
     r"\1\2<redacted>"),
]

SECRET_KEYS = re.compile(r"(?i)(token(?!_file)|password|passwd|secret|api_?key|chat_id)$")


def text(s: str) -> str:
    if not s:
        return s
    for rx, rep in _PATTERNS:
        s = rx.sub(rep, s)
    return s


def obj(v, _depth: int = 0):
    """Redact a JSON-like structure: secret-named keys lose their value; every string is scanned."""
    if _depth > 20:
        return "<too deep>"
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if isinstance(k, str) and SECRET_KEYS.search(k) and x not in (None, "", 0, False):
                out[k] = "<redacted>"
            else:
                out[k] = obj(x, _depth + 1)
        return out
    if isinstance(v, (list, tuple)):
        return [obj(x, _depth + 1) for x in v]
    if isinstance(v, str):
        return text(v)
    return v
