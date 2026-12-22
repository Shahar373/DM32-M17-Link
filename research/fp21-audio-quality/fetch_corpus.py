#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fetches the evaluation speech: 8 Hebrew and 8 English utterances (4 female and 4 male where the split has both) from the dev split of
Google FLEURS (CC BY 4.0, https://huggingface.co/datasets/google/fleurs), chosen by a fixed rule. Real human speech with
transcripts. The archives (about 320 MB) stay in _work/ (ignored); clips.json records what was chosen."""
from __future__ import annotations

import hashlib
import json
import sys
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE / "_work" / "corpus"
BASE = "https://huggingface.co/datasets/google/fleurs/resolve/main/data"
PER_GENDER = 4


def get(url: str, dst: Path) -> None:
    if not dst.exists():
        print("fetching", url)
        tmp = dst.with_suffix(dst.suffix + ".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.rename(dst)


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    clips = []
    for lang, code in (("he", "he_il"), ("en", "en_us")):
        get(f"{BASE}/{code}/dev.tsv", WORK / f"{code}.tsv")
        get(f"{BASE}/{code}/audio/dev.tar.gz", WORK / f"{code}.tar.gz")
        rows = [r.split("\t") for r in (WORK / f"{code}.tsv").read_text(encoding="utf-8").splitlines()]
        rows = sorted((r for r in rows if len(r) >= 7), key=lambda r: r[1])
        chosen, seen = {"FEMALE": [], "MALE": []}, set()
        usable = [r for r in rows if r[6].strip() in chosen and 4 * 16000 <= int(r[5]) <= 9 * 16000]
        have = {g: len({r[0] for r in usable if r[6].strip() == g}) for g in chosen}
        quota = {g: min(PER_GENDER, have[g]) for g in chosen}          # FLEURS he_il dev has male speakers only:
        for g in quota:                                                 # the other gender fills the language to 8
            quota[g] += min(have[g] - quota[g], max(0, 2 * PER_GENDER - sum(quota.values())))
        for r in usable:         # fixed rule: by file name, 4-9 s, one clip per sentence
            sid, name, text, gender = r[0], r[1], r[2], r[6].strip()
            if len(chosen[gender]) < quota[gender] and sid not in seen:
                chosen[gender].append((name, text))
                seen.add(sid)
        want = {n: (g, t) for g, v in chosen.items() for n, t in v}
        with tarfile.open(WORK / f"{code}.tar.gz") as tar:
            for m in tar:
                name = Path(m.name).name
                if m.isfile() and name in want:
                    data = tar.extractfile(m).read()
                    g, text = want[name]
                    cid = f"{lang}_{g[0].lower()}_{name[:6]}"
                    (WORK / f"{cid}.wav").write_bytes(data)
                    clips.append({"id": cid, "lang": lang, "gender": g.lower(), "text": text, "source_file": name,
                                  "sha256": hashlib.sha256(data).hexdigest()})
    clips.sort(key=lambda c: c["id"])
    (HERE / "clips.json").write_text(json.dumps(clips, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(clips)} clips in {WORK}")
    return 0 if len(clips) == 16 else 1


if __name__ == "__main__":
    sys.exit(main())
