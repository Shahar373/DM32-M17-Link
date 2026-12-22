# SPDX-License-Identifier: MIT
"""Level-matched, blind A/B listening page. Offline: one HTML file plus WAVs, works from file://, no network code.

Every version of one item gets exactly the same active-speech level. File names are hashes and the order is shuffled;
the key is in key.json and inside the page, shown only after "Reveal" (do not open key.json before rating)."""
from __future__ import annotations

import hashlib
import html
import json
import random
from pathlib import Path

import numpy as np

from audiolab import rfdsp
from audiolab.wavio import write_wav

FS = 8000
TARGET_DB = -24.0
PEAK = 0.97


def level_match(signals: dict[str, np.ndarray], target_db: float = TARGET_DB) -> dict[str, np.ndarray]:
    """One common active RMS for all versions of an item; lowered for all of them if any one would clip."""
    rms = {k: rfdsp.active_rms(np.asarray(v, np.float64)) for k, v in signals.items()}
    target = 10 ** (target_db / 20)
    for k, v in signals.items():
        peak = float(np.max(np.abs(v))) if v.size else 0.0
        if peak > 0 and rms[k] > 1e-9:
            target = min(target, PEAK * rms[k] / peak)
    return {k: (v * (target / rms[k]) if rms[k] > 1e-9 else v) for k, v in signals.items()}


_PAGE = """<!doctype html><meta charset="utf-8"><title>__TITLE__</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; media-src 'self' file:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:">
<style>body{font:15px system-ui,sans-serif;max-width:760px;margin:20px auto;padding:0 12px}
section{border:1px solid #8886;border-radius:8px;padding:10px;margin:12px 0}
.row{display:flex;gap:8px;align-items:center;margin:6px 0;flex-wrap:wrap}.row b{width:1.5em}
audio{height:32px}.key{color:#06c;display:none}button{padding:6px 12px}</style>
<h1>__TITLE__</h1>
<p>Headphones, quiet room, one volume for the whole test. Rate every version 1 (very bad) to 5 (excellent) for
<b>how easy the words are to understand</b>, then use the note box for tone ("metallic", "muffled", "noisy").
All versions of an item have the same speech level. Nothing is sent anywhere.</p>
<div id="items"></div>
<button id="reveal">Reveal versions</button> <button id="save">Download ratings (JSON)</button>
<script>
const M=__DATA__, R={};
const root=document.getElementById('items');
for(const it of M.items){const s=document.createElement('section');
 const h=document.createElement('h3');h.textContent=it.title;s.append(h);
 if(it.text){const p=document.createElement('p');p.dir='auto';p.textContent=it.text;s.append(p);}
 for(const c of it.clips){const d=document.createElement('div');d.className='row';
  const b=document.createElement('b');b.textContent=c.letter;const a=document.createElement('audio');
  a.controls=true;a.preload='none';a.src=c.file;
  a.onplay=()=>document.querySelectorAll('audio').forEach(o=>{if(o!==a)o.pause()});
  const sel=document.createElement('select');for(const v of ['-','1','2','3','4','5'])sel.add(new Option(v));
  const n=document.createElement('input');n.placeholder='note';
  const k=document.createElement('span');k.className='key';k.textContent=c.variant;
  const key=it.id+':'+c.letter;R[key]={item:it.id,variant:c.variant,rating:null,note:''};
  sel.onchange=()=>R[key].rating=sel.value==='-'?null:+sel.value;n.oninput=()=>R[key].note=n.value;
  d.append(b,a,sel,n,k);s.append(d);}
 root.append(s);}
document.getElementById('reveal').onclick=()=>document.querySelectorAll('.key').forEach(e=>e.style.display='inline');
document.getElementById('save').onclick=()=>{const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([JSON.stringify(Object.values(R),null,1)],{type:'application/json'}));
 a.download='fp21-ratings.json';a.click();};
</script>
"""


def build(items: list[dict], out: Path, title: str, seed: int | None = None) -> None:
    """items: [{id, title, text?, signals: {variant: float 8 kHz}}]. Writes out/index.html, out/key.json, out/audio/."""
    (out / "audio").mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    data = {"items": []}
    for it in items:
        signals = level_match(it["signals"])
        names = list(signals)
        rng.shuffle(names)
        clips = []
        for i, variant in enumerate(names):
            fname = hashlib.sha256(f"{seed}|{rng.random()}|{it['id']}|{variant}".encode()).hexdigest()[:12] + ".wav"
            write_wav(out / "audio" / fname, signals[variant], FS)
            clips.append({"letter": chr(65 + i), "file": f"audio/{fname}", "variant": variant})
        data["items"].append({"id": it["id"], "title": it["title"], "text": it.get("text", ""), "clips": clips})
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    (out / "index.html").write_text(_PAGE.replace("__TITLE__", html.escape(title)).replace("__DATA__", blob),
                                    encoding="utf-8")
    (out / "key.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
