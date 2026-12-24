# SPDX-License-Identifier: MIT
"""tools/fp31/resource_report.py on made-up build logs (SYNTHETIC)."""
import copy
import importlib.util
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("resource_report", ROOT / "tools/fp31/resource_report.py")
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)
BASE = json.loads((ROOT / "tools/fp31/resource_baseline.json").read_text(encoding="utf-8"))
FULL = "m17link-fp3-full"


def evidence(d, profiles):
    log = []
    for p, v in profiles.items():
        log += [f"=== {p}: make BOARD=dm32", f"           FLASH:      {v['flash']} B       880 KB     1.00%", f"             RAM:      {v['ram']} B     211456 B     1.00%"]
        rows = [f"  {t:<8} ok   stack  2048  deepest  1000  free  {n}  ({t}, x.c:1)" for t, n in v.get("stack", {}).items()]
        (d / f"stack-{p}.txt").write_text("\n".join(rows) + "\nstack check dm32: every task fits\n")
    (d / "build-checks.txt").write_text("\n".join(log) + "\n")
    return d


def run(tmp_path, capsys, profiles, *more):
    code = rr.main(["--evidence", str(evidence(tmp_path, profiles)), "--baseline", str(ROOT / "tools/fp31/resource_baseline.json"),
                    "--json", str(tmp_path / "o.json"), *more])
    f = tmp_path / "o.json"
    return code, capsys.readouterr().out, json.loads(f.read_text()) if f.exists() else None


def test_the_baseline_is_the_installed_candidates_size():
    full = BASE["profiles"][FULL]
    assert (full["flash"], full["ram"], full["stack"]["ui"]) == (764152, 177280, 636) and BASE["kind"] == "static"


def test_the_same_build_has_no_warning_and_claims_no_runtime(tmp_path, capsys):
    code, out, o = run(tmp_path, capsys, BASE["profiles"])
    assert code == 0 and o["warnings"] == [] and o["runtime"] is None and "NOT TESTED" in out
    room = {r["item"]: r["room"] for r in o["static"] if r["profile"] == FULL}
    assert (room["flash"], room["ram"], room["stack ui"]) == (1800, 2457, 28)


def test_growth_and_lost_stack_are_named(tmp_path, capsys):
    p = copy.deepcopy(BASE["profiles"])
    p[FULL]["flash"] += 2000
    p[FULL]["stack"]["ui"] -= 8
    code, out, o = run(tmp_path, capsys, p)
    assert code == 0 and len(o["warnings"]) == 2 and "200 B over the 85 % line" in out and "task ui has 8 B less" in out


def test_missing_evidence_is_an_error_not_a_good_report(tmp_path, capsys):
    p = copy.deepcopy(BASE["profiles"])
    del p[FULL]
    code, out, o = run(tmp_path, capsys, p)
    assert code == 2 and FULL in out and o is None


def test_another_region_size_is_refused(tmp_path, capsys):
    evidence(tmp_path, BASE["profiles"])
    f = tmp_path / "build-checks.txt"
    f.write_text(f.read_text().replace("880 KB", "900 KB"))
    assert rr.main(["--evidence", str(tmp_path), "--baseline", str(ROOT / "tools/fp31/resource_baseline.json")]) == 2


def test_runtime_values_need_a_category_and_stay_apart(tmp_path, capsys):
    r = {"category": "OWNER-REPORTED HARDWARE", "source": "example", "date": "2026-01-01", "image_sha256": "0" * 64, "stack_free": {"ui": 900}}
    f = tmp_path / "rt.json"
    f.write_text(json.dumps(r))
    code, out, o = run(tmp_path, capsys, BASE["profiles"], "--runtime", str(f))
    assert code == 0 and o["runtime"]["stack_free"] == {"ui": 900}
    assert next(x["now"] for x in o["static"] if x["profile"] == FULL and x["item"] == "stack ui") == 636
    f.write_text(json.dumps(r | {"category": "SIMULATED"}))
    assert run(tmp_path, capsys, BASE["profiles"], "--runtime", str(f))[0] == 2
