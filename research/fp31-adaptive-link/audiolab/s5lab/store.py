# SPDX-License-Identifier: MIT
"""The speech clips on this computer: imported, recorded with consent, and the CC BY clips the repository already holds."""
from __future__ import annotations

import datetime
import json
import os
import re
import secrets
import shutil
import wave

import numpy as np

from . import ROOT, audio, home

MAX_BYTES, MAX_SECONDS = 200_000_000, 600


def data():
    d = home() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def builtin():
    """FLEURS clips (CC BY 4.0) from the repository's listening pages. Two of the Hebrew ones come with their whole text."""
    out, seen = {}, {"he": 0, "en": 0}
    for d in ("fp21-audio-quality", "m17link-hd-voice-data"):
        p = ROOT / "research" / d / "listening"
        if not (p / "key.json").exists():
            continue
        for it in json.loads((p / "key.json").read_text(encoding="utf-8"))["items"]:
            f = next((c["file"] for c in it["clips"] if c["variant"] in ("source", "no codec")), None)
            if f:
                lang = it["id"][:2]
                seen[lang] += 1
                out[f"b{len(out)}"] = {"name": f"{'עברית' if lang == 'he' else 'אנגלית'}, דוגמה {seen[lang]}", "text": it["text"], "origin": "builtin", "lang": lang,
                                       "known": False, "path": str(p / f)}
    return out


def clips():
    return {**read_json(data() / "clips.json", {}), **builtin()}


def load(cid):
    """-> int16 at 8 kHz and at the lab's level"""
    c = clips()[cid]
    p = c.get("path") or data() / "clips" / f"{cid}.wav"
    with wave.open(str(p)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2")
    return audio.to_pcm(x / 32768.0) if c["origin"] == "builtin" else x.copy()


def add(body, name="", text="", origin="import", consent=False, known=False, cut=True):
    """-> the new ids. The original file is not kept; what is kept is 8 kHz speech at the lab's level."""
    if not consent:
        raise ValueError("נדרש אישור הסכמה של הדובר או הדוברת")
    if origin not in ("import", "mic") or len(body) > MAX_BYTES:
        raise ValueError("הקובץ גדול מדי" if len(body) > MAX_BYTES else "origin")
    x, rate = audio.read_wav(body)
    if len(x) / rate > MAX_SECONDS:
        raise ValueError("ההקלטה ארוכה מעשר דקות. יש לחלק אותה לקבצים")
    if len(x) / rate < .5:
        raise ValueError("ההקלטה קצרה מחצי שנייה")
    x = audio.to_8k(x, rate)
    parts = audio.split(x, audio.FS) if cut else [(0, len(x))]
    have, new = read_json(data() / "clips.json", {}), []
    name = re.sub(r"\s+", " ", name).strip()[:80] or "הקלטה"
    pcm = [audio.to_pcm(x[a:b]) for a, b in parts]
    (data() / "clips").mkdir(exist_ok=True)
    for i, p in enumerate(pcm):
        cid = "c" + secrets.token_hex(5)
        (data() / "clips" / f"{cid}.wav").write_bytes(audio.wav_bytes(p))
        have[cid] = {"name": name + (f" ({i + 1})" if len(pcm) > 1 else ""), "text": text.strip()[:2000] if len(pcm) == 1 else "", "origin": origin, "lang": "he",
                     "known": bool(known), "consent": now()}
        new.append(cid)
    write_json(data() / "clips.json", have)
    return new


def update(cid, text=None, known=None, name=None):
    have = read_json(data() / "clips.json", {})
    if cid not in have:
        raise KeyError(cid)
    for k, v in (("text", text), ("name", name)):
        if v is not None:
            have[cid][k] = str(v).strip()[:2000]
    if known is not None:
        have[cid]["known"] = bool(known)
    write_json(data() / "clips.json", have)


def delete(cid):
    have = read_json(data() / "clips.json", {})
    if have.pop(cid, None) is None:
        raise KeyError(cid)
    write_json(data() / "clips.json", have)
    (data() / "clips" / f"{cid}.wav").unlink(missing_ok=True)


def wipe():
    """Everything the user put in or answered. The built codecs stay."""
    shutil.rmtree(home() / "data", ignore_errors=True)
