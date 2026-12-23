# SPDX-License-Identifier: MIT
"""Sources and switches of the apps service as profile m17link-preview-rc2-fp21 builds them (config/features.mk)."""
FILES = "vd msgr quick qsync lq store log lt apps posrep d1 dt1 rcfg rpol rsrc rtel rdry rtx gws1".split()
DEFS = ["M17L_APPS_NO_PERSIST=1", "M17L_RELIABLE=1", "M17L_APPS_POSREP=1", "M17L_RC21=1", "M17L_RC23=1", "M17L_D1=1",
        "M17L_DT1=1", "M17L_RC23_TX=1", "M17L_RC23_GWS1=1", "M17L_RTX_DIAG=1"]


def sources(base):
    d = base / "firmware/apps"
    return [d / f"m17l_{f}.c" for f in FILES], [d]
