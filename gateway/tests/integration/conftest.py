# SPDX-License-Identifier: MIT
"""Fixtures for the integration tests: a complete Gateway on the simulator backend (deterministic: the simulated
world's automatic traffic is off) served through FastAPI's TestClient, which runs the application's lifespan, so the
gateway really starts and stops."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.security import TokenStore

pytestmark = pytest.mark.integration

TG = {"enabled": True, "mode": "mock", "allowed_users": [1001], "admin_users": [1000],
      "routes": [{"chat_id": 5001, "station": "4X1ABC"}]}


@pytest.fixture
def sim_app(make_cfg):
    """``sim_app(**sections) -> (gw, app)``; the gateway runs once a TestClient enters."""
    def _make(sub: str = "api", **sections):
        sections.setdefault("security", {"auth_required": False})
        sections.setdefault("telegram", TG)
        cfg = make_cfg(sub, **sections)
        gw = Gateway(cfg)
        gw.backend.auto_traffic = False
        return gw, create_app(gw, static_dir="/nonexistent")
    return _make


@pytest.fixture
def client(sim_app):
    gw, app = sim_app()
    with TestClient(app) as c:
        c.gw = gw
        yield c


def tokens_for(gw) -> TokenStore:
    import os
    return TokenStore(gw.cfg.security.token_file or os.path.join(gw.cfg.gateway.data_dir, "tokens.json"))
