# SPDX-License-Identifier: MIT
"""Extension point for Session 1's updater (docs/fp31/s2/UPDATE_EXTENSION.md). Studio itself never flashes."""
from __future__ import annotations

_update_provider = None


def register_update_provider(provider) -> None:
    """`provider.status()` -> {"available": bool, "reason": str}."""
    global _update_provider
    _update_provider = provider


def update_status() -> dict:
    if _update_provider is None:
        return {"available": False, "reason": "updater_not_integrated"}
    return _update_provider.status()
