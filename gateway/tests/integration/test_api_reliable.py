# SPDX-License-Identifier: MIT
"""Reliable-messaging info and the operator's capability word through the real API (SIMULATION)."""
from __future__ import annotations


def test_api_info_and_operator_peer_word(client):
    d = client.get("/api/v1/reliable").json()
    assert d["owner"] == "gateway" and d["simulation_only"] is True and d["enabled"] is False and d["peers"] == []
    r = client.post("/api/v1/reliable/peers/4x1abc", json={"acks": "no"})
    assert r.status_code == 200 and r.json()["acks"] == "no" and r.json()["source"] == "operator"
    assert client.post("/api/v1/reliable/peers/4X1ABC", json={"acks": "maybe"}).status_code == 422
    assert client.get("/api/v1/reliable").json()["peers"][0]["station"] == "4X1ABC"
