#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Evaluation speech: PER_GENDER female and male utterances in Hebrew and English from Google FLEURS (CC BY 4.0).

The FP2.1 study used 8 clips per language, all Hebrew ones male, because FLEURS he_il dev and test have no female speakers. The
Hebrew train split has them, so Hebrew comes from train and English from dev. Fixed rule: in archive order, 4 to 9 s, one clip per
sentence, none of the 16 clips of the FP2.1 study. The archives are streamed and the stream is closed when the quota is full (Hebrew
train is 1.8 GB). FLEURS publishes no speaker ids, so clips of one gender may share a speaker."""
import hashlib, json, sys, tarfile, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
WORK = HERE / "_work" / "corpus"
OLD = HERE.parent / "fp21-audio-quality" / "clips.json"
BASE = "https://huggingface.co/datasets/google/fleurs/resolve/main/data"
PER_GENDER = 16


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    old = {c["source_file"] for c in json.loads(OLD.read_text(encoding="utf-8"))}
    clips = []
    for lang, code, split in (("he", "he_il", "train"), ("en", "en_us", "dev")):
        rows = urllib.request.urlopen(f"{BASE}/{code}/{split}.tsv").read().decode("utf-8").splitlines()
        meta = {r[1]: r for r in (x.split("\t") for x in rows) if len(r) >= 7 and 4 * 16000 <= int(r[5]) <= 9 * 16000}
        need = {"FEMALE": PER_GENDER, "MALE": PER_GENDER}
        seen = set()
        with urllib.request.urlopen(f"{BASE}/{code}/audio/{split}.tar.gz") as resp, tarfile.open(fileobj=resp, mode="r|gz") as tar:
            for m in tar:
                name = Path(m.name).name
                r = meta.get(name)
                if r is None or name in old or r[0] in seen or need.get(r[6].strip(), 0) <= 0:
                    continue
                data = tar.extractfile(m).read()
                g = r[6].strip()
                need[g] -= 1
                seen.add(r[0])
                cid = f"{lang}_{g[0].lower()}_{name[:8]}"
                (WORK / f"{cid}.wav").write_bytes(data)
                clips.append({"id": cid, "lang": lang, "gender": g.lower(), "text": r[2], "split": split, "source_file": name,
                              "sha256": hashlib.sha256(data).hexdigest()})
                if not any(need.values()):
                    break
        print(lang, "missing", need, flush=True)
    clips.sort(key=lambda c: c["id"])
    (HERE / "results" / "clips.json").write_text(json.dumps(clips, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if len(clips) == 4 * PER_GENDER else 1


if __name__ == "__main__":
    sys.exit(main())
