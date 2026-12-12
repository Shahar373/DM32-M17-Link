# SPDX-License-Identifier: MIT
"""plugins/onair/manifest.json against the rules OnAir's manifest parser applies (audited from
core/src/plugin/manifest.cpp at OnAir 7512830; see docs/development/ONAIR_INTEGRATION.md)."""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
M = json.loads((ROOT / "plugins/onair/manifest.json").read_text())


def test_required_fields_and_limits():
    assert re.fullmatch(r"[a-z0-9._-]{1,64}", M["id"]) and not M["id"].startswith("onair")
    assert len(M["name"]) <= 80 and "onair" not in M["name"].lower().split()[0]
    assert re.fullmatch(r"\d+(\.\d+)*([-+][0-9A-Za-z.]+)?", M["version"]) and len(M["version"]) <= 32
    assert len(M["author"]) <= 120 and len(M["license"]) <= 80 and M["license"] == "MIT"
    assert len(M.get("description", "")) <= 2000
    assert M["kind"] in ("mode", "action", "source", "panel-lite") and M["abi_version"] == 1
    assert set(M["permissions"]) <= {"network", "filesystem", "audio-out", "record", "spawn-process"}
    assert M["permissions"] == ["audio-out"]  # honest: only what the code uses
    for k, v in M["library"].items():
        assert k in ("macos", "linux", "windows") and "/" not in v and "\\" not in v


def test_modes_and_settings():
    assert 1 <= len(M["modes"]) <= 16
    for m in M["modes"]:
        assert re.fullmatch(r"[a-z0-9_-]{1,32}", m["id"]) and len(m["name"]) <= 60
        assert m["default_frequency_hz"] > 0 and m["bandwidth_hz"] > 0
    assert len(M["settings"]) <= 64
    for s in M["settings"]:
        assert s["type"] in ("slider", "checkbox", "combo", "text") and s["key"] and s["label"]


def test_vtable_id_matches_manifest():
    src = (ROOT / "plugins/onair/src/m17link_onair.c").read_text()
    assert f'#define PLUGIN_ID "{M["id"]}"' in src
    assert len(json.dumps(M)) < 64 * 1024
