# SPDX-License-Identifier: MIT
"""Tests for the Phase 15A memory tools (tools/memory). Pure-Python parts always run; the checks on a real image run
only when a measured matrix row exists in firmware/_work/memory (they are reported as skipped otherwise, never
hidden).

    python3 -m pytest -q tests/memory
"""
import importlib.util
import json
import os

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WORK = os.path.join(ROOT, "firmware", "_work", "memory")


def load(name):
	spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "tools", "memory", name + ".py"))
	m = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(m)
	return m


an = load("analyze_firmware")
mr = load("make_reports")


@pytest.mark.parametrize("obj,sym,group", [
	("m17link_apps/m17l_scope.o", "m17l_scope_poll", "Band Scope"),
	("m17link_apps/m17l_msgr.o", "m17l_msgr_init", "Messenger"),
	("core/ui/m17h_text.o", "m17h_glyph", "Hebrew"),
	("core/radio/radio_sm.o", "dtmf_poll", "Analog FM"),
	("drivers/modem/hrc7000/hrc7000.o", "ctcss_by_addr", "Analog FM"),
	("core/radio/radio_am.o", "radio_am_tx_refused", "AM"),
	("core/net/tcp.o", "conns", "Networking"),
	("core/dmr/dmrData.o", "ipPacket", "DMR"),
	("platform/hrc7000/main.o", "ucHeap", "RTOS"),
	("<linker script>", "_Irq_Stack_Size", "RTOS"),
	("core/ui/gfx.o", "fb_words", "UI"),
	("libc.a(libc_a-locale.o)", "__global_locale", "C runtime"),
])
def test_classify(obj, sym, group):
	assert an.classify(obj, sym) == group


def test_groups_are_known():
	for _, g in an.OBJ_RULES + an.SYM_RULES:
		assert g in an.GROUPS


def _row(i, fl, ra):
	return {"id": i, "summary": {}, "vs_b00": {"flash_used": fl, "ram_used": ra}}


def test_interactions():
	by = {"B03a": _row("B03a", -900, 0), "B03b": _row("B03b", -3416, -112), "B03": _row("B03", -7212, -112)}
	res = {r["bundle"]: r for r in mr.interactions(by)}
	assert res["B03"]["status"] == "MEASURED"
	assert res["B03"]["sum_flash"] == -4316
	assert res["B03"]["interaction_flash"] == -2896
	assert res["B03"]["interaction_ram"] == 0
	assert res["B04"]["status"] == "NOT TESTED"


def test_targets():
	s = {"ram_percent": 77.7, "flash_percent": 70.54, "ram_free": 47152, "flash_free": 265472}
	ev = {e["target"]: e for e in mr.target_eval(s)}
	assert ev["Target A"]["ram_ok"] and ev["Target A"]["flash_ok"]
	assert ev["Target B"]["ram_ok"] and ev["Target B"]["flash_ok"]
	assert not ev["Stretch"]["ram_ok"]
	assert not ev["Absolute stretch"]["ram_ok"] and not ev["Absolute stretch"]["flash_ok"]


def test_budget_policy_margin_in_every_scenario():
	bud = json.load(open(os.path.join(ROOT, "firmware", "memory", "budgets.json")))
	for sc, ids in bud["scenarios"].items():
		assert "L" in ids, f"{sc} must reserve the safety margin"
	labels = {i["label"] for i in bud["items"]}
	assert labels <= {"MEASURED", "ESTIMATED", "MIXED", "POLICY"}


def _analysis(i):
	p = os.path.join(WORK, i, "analysis.json")
	if not os.path.exists(p):
		pytest.skip(f"{i} not measured (run tools/memory/build_matrix.sh {i})")
	return json.load(open(p))


@pytest.mark.parametrize("i", ["B00", "B18", "B19"])
def test_accounting_reconciles(i):
	a = _analysis(i)
	assert a["accounting_ok"], a["discrepancies"]
	assert a["size_check"]["ok"]
	s = a["summary"]
	assert s["flash_used"] == s["flash_text"] + s["flash_rodata"] + s["flash_ramfunc_load"] + s["flash_data_load"]
	g = sum(v["ram"] for v in a["groups"].values())
	assert g + s["ram_padding"] == s["ram_used"]  # padding includes the gaps between sections


def test_baseline_reproduces_physical_image():
	a = _analysis("B00")
	assert a["sha256"] == "84ef3207a97a6583670416d0e46b5ded121b8da3b2ae3c43fecc68cdb081798f"


@pytest.mark.parametrize("i,gone", [("B18", ["Band Scope"]), ("B19", ["Band Scope"])])
def test_removed_groups_are_gone(i, gone):
	a = _analysis(i)
	# m17l_rf_scope_enabled() stays linked as a 4-byte "return false" query (scope_on is never written
	# without the scope screen, so LTO folds it). It holds no state; nothing else of the group may remain.
	allowed = {"m17l_rf_scope_enabled"}
	for g in gone:
		assert a["groups"].get(g, {}).get("ram", 0) == 0
		left = [o for o in a["objects"] if o.get("group") == g]
		assert {o["symbol"] for o in left} <= allowed, left
		assert sum(o["size"] for o in left) <= 4
