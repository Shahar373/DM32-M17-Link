# SPDX-License-Identifier: MIT
"""The optional parts of the product as Studio sees them (docs/fp31/s2/OPTIONAL_FEATURES.md).

Studio has no updater and no RF engine of its own. It says what state each part is in and opens the part's own
screens. States: `unavailable`, `installed` (on this computer), `simulated` (this demonstration stands in for it),
`connected` (the configured gateway reported it) and `unknown` (the gateway is there but did not say)."""
from __future__ import annotations

import importlib.util
import subprocess
import sys

# id -> (kind, gateway module or None for a page every gateway has, page on the gateway)
FEATURES = {
    "firmware_update": ("updater", "update", "/update"),
    "version_history": ("updater", "update", "/update"),
    "recovery": ("updater", "update", "/update"),
    "mapping": ("gateway", None, "/map"),
    "rf_lab": ("gateway", "lab", "/lab"),
    "experiment_reports": ("gateway", "lab", "/lab"),
}


def updater_installed() -> bool:
    """Session 1's updater can be started from here only from a source checkout that has it."""
    return not getattr(sys, "frozen", False) and importlib.util.find_spec("m17link_updater") is not None


def catalog(*, demo: bool, probe: dict | None) -> list[dict]:
    """`probe` is the last gateway test the person asked for, or None. Nothing is contacted here."""
    reachable = bool(probe and probe.get("reachable"))
    modules = probe.get("modules") if reachable else None
    out = []
    for name, (kind, module, page) in FEATURES.items():
        row = {"id": name, "state": "unavailable", "page": None, "can_launch": False, "reason": "needs_gateway"}
        local = kind == "updater" and updater_installed()
        if reachable and (module is None or (modules is not None and module in modules)):
            row.update(state="connected", page=page, reason=None)
        elif local:
            # the real updater talks to real radios: never started from a demonstration
            row.update(state="installed", can_launch=not demo, reason="demo_mode" if demo else None)
        elif reachable and modules is None:
            row.update(state="unknown", page=page, reason="sign_in_at_gateway")
        elif kind == "updater":
            row["reason"] = "updater_not_installed"
        elif reachable:
            row["reason"] = "gateway_lacks_module"
        out.append(row)
    return out


def launch_updater(*, demo: bool) -> bool:
    """Session 1's own window, in its own process; it takes the port lease itself. Only on a person's request."""
    if demo or not updater_installed():
        return False
    subprocess.Popen([sys.executable, "-m", "m17link_updater", "gui"])
    return True
