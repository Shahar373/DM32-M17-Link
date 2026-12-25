#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Resource report of one built DM32 image: sections, tasks, modules, largest symbols, and the 85 % budget check.

    resource_report.py BUILD_DIR --stack STACK_TXT --json OUT.json [--md OUT.md] [--top 60]
    resource_report.py BUILD_DIR --budget            exit 1 above 85 % of flash or static RAM
    resource_report.py --compare A.json B.json ...   a Markdown table, the first file being the reference

BUILD_DIR holds rfoundry_dm32.map (firmware/scripts/build_profiles.sh); STACK_TXT is `make stack-check`'s output. All
figures are static (BUILD evidence): nothing here was measured on a radio."""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "firmware/scripts"), str(ROOT / "tools/fwmatrix")]
import resource_audit  # noqa: E402

FLASH_REGION, RAM_REGION, MODEM_REGION = 901_120, 211_456, 12_128      # docs/fp31/RESOURCE_BUDGET.md
SHARE = 85
FLASH = (".text", ".rodata", ".ramfunc", ".data")
RAM = (".vectors", ".ramfunc", ".ram_lo", ".data", ".bss", ".rtos_heap")
TASK = re.compile(r"^\s+(\S+)\s+(ok|FAIL\w*|over\w*)\s+stack\s+(\d+)\s+deepest\s+(\d+)\s+free\s+(-?\d+)\s+\((.*)\)")


def limits() -> dict[str, int]:
    return {"flash": FLASH_REGION * SHARE // 100, "ram": RAM_REGION * SHARE // 100}


def tasks(text: str) -> dict[str, dict]:
    out, last = {}, None
    for line in text.splitlines():
        m = TASK.match(line)
        if m:
            last = out[m.group(1)] = {"stack": int(m.group(3)), "deepest": int(m.group(4)), "free": int(m.group(5)),
                                      "entry": m.group(6), "path": ""}
        elif last is not None and not last["path"] and " > " in line:
            last["path"] = line.strip()
    return out


def ram_span(text: str) -> int:
    """Static RAM as the linker counts it: first to last output section, alignment gaps included."""
    at = {m[1]: (int(m[2], 16), int(m[3], 16)) for m in re.finditer(r"^(\.[a-z_]+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)", text, re.M)
          if m[1] in RAM and int(m[3], 16)}
    return max(a + n for a, n in at.values()) - min(a for a, _ in at.values()) if at else 0


def report(build: pathlib.Path, stack: pathlib.Path | None, top: int) -> dict:
    flash, ram, modem, syms, totals = resource_audit.parse(str(build / "rfoundry_dm32.map"))
    used = {"flash": sum(totals.get(s, 0) for s in FLASH), "ram": ram_span((build / "rfoundry_dm32.map").read_text(errors="replace")),
            "modem_sram": totals.get(".modem_bss", 0)}
    image = build / "rfoundry_dm32.bin"
    if image.exists():
        used["flash"] = image.stat().st_size

    def big(kind: tuple[str, ...]) -> list[dict]:
        rows = sorted((s for s in syms if s[1] in kind), reverse=True)[:top]
        return [{"bytes": a, "section": b, "symbol": re.sub(r"^\.(text|rodata|bss|data|ram_lo|ramfunc|modem_bss)\.", "", c),
                 "module": d} for a, b, c, d in rows]

    return {"evidence": "BUILD (static)", "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest() if image.exists() else None,
            "used": used, "limits_85_percent": limits(),
            "sections": {k: totals[k] for k in (*dict.fromkeys(FLASH + RAM), ".modem_bss") if k in totals},
            "tasks": tasks(stack.read_text()) if stack else {},
            "modules": {"flash": dict(flash.most_common()), "ram": dict(ram.most_common()), "modem_sram": dict(modem.most_common())},
            "largest": {"flash": big((".text", ".rodata", ".ramfunc", ".data")), "ram": big((".ram_lo", ".bss", ".rtos_heap", ".data")),
                        "modem_sram": big((".modem_bss",))}}


def over_budget(used: dict[str, int]) -> list[str]:
    return [f"{k}: {used[k]:,} B is above {SHARE} % of its region ({v:,} B)" for k, v in limits().items() if used[k] > v]


def markdown(r: dict, title: str) -> str:
    lim, u = r["limits_85_percent"], r["used"]
    o = ["<!-- SPDX-License-Identifier: MIT -->", f"# {title}", "", "Evidence: BUILD, static. Made by `tools/fwmatrix/resource_report.py`; nothing was measured on a radio.", "",
         f"Image SHA-256 `{r['image_sha256']}`.", "", "| | Used | 85 % line | Left |", "|---|---|---|---|"]
    o += [f"| {k} | {u[k]:,} | {lim[k]:,} | {lim[k] - u[k]:,} |" for k in ("flash", "ram")]
    o += [f"| modem SRAM | {u['modem_sram']:,} | (region {MODEM_REGION:,}) | {MODEM_REGION - u['modem_sram']:,} |", "", "## Sections", "", "| Section | Bytes |", "|---|---|"]
    o += [f"| `{k}` | {v:,} |" for k, v in r["sections"].items()]
    o += ["", "## Tasks", "", "| Task | Stack | Deepest | Free | Entry |", "|---|---|---|---|---|"]
    o += [f"| {k} | {t['stack']:,} | {t['deepest']:,} | {t['free']:,} | `{t['entry']}` |" for k, t in r["tasks"].items()]
    for k, name in (("flash", "Flash"), ("ram", "RAM")):
        o += ["", f"## {name} by module (512 B and more)", "", "| Module | Bytes |", "|---|---|"]
        o += [f"| {m} | {v:,} |" for m, v in r["modules"][k].items() if v >= 512]
    for k, name in (("flash", "flash"), ("ram", "RAM"), ("modem_sram", "modem SRAM")):
        o += ["", f"## Largest {name} symbols", "", "| Bytes | Section | Symbol | Module |", "|---|---|---|---|"]
        o += [f"| {s['bytes']:,} | `{s['section']}` | `{s['symbol']}` | {s['module']} |" for s in r["largest"][k]]
    return "\n".join(o) + "\n"


def compare(files: list[pathlib.Path]) -> str:
    rs = [json.loads(f.read_text()) for f in files]
    o = ["| | " + " | ".join(f.stem.replace("resources-", "") for f in files) + " |", "|---|" + "---|" * len(files)]

    def row(name: str, vals: list) -> str:
        cells = [f"{v:,}" + (f" ({v - vals[0]:+,})" if i and None not in (v, vals[0]) else "") if v is not None else "–" for i, v in enumerate(vals)]
        return f"| {name} | " + " | ".join(cells) + " |"
    o += [row(k, [r["used"][k] for r in rs]) for k in ("flash", "ram", "modem_sram")]
    o += [row(f"stack free: {t}", [r["tasks"].get(t, {}).get("free") for r in rs]) for t in rs[0]["tasks"]]
    return "\n".join(o)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("build", nargs="*", type=pathlib.Path)
    ap.add_argument("--stack", type=pathlib.Path)
    ap.add_argument("--json", type=pathlib.Path)
    ap.add_argument("--md", type=pathlib.Path)
    ap.add_argument("--title", default="Resource report")
    ap.add_argument("--top", type=int, default=60)
    ap.add_argument("--budget", action="store_true")
    ap.add_argument("--compare", action="store_true")
    a = ap.parse_args(argv)
    if a.compare:
        print(compare(a.build))
        return 0
    if len(a.build) != 1:
        ap.error("one build directory")
    r = report(a.build[0], a.stack, a.top)
    if a.json:
        a.json.write_text(json.dumps(r, indent=1) + "\n")
    if a.md:
        a.md.write_text(markdown(r, a.title))
    print(f"flash {r['used']['flash']:,} B, RAM {r['used']['ram']:,} B, modem SRAM {r['used']['modem_sram']:,} B")
    bad = over_budget(r["used"]) if a.budget else []
    for b in bad:
        print("over budget:", b, file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
