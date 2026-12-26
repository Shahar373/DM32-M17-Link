# SPDX-License-Identifier: MIT
"""The web path, end to end on the host: HTTP router → request files → updater service → simulated radio B."""
import os
import sys
import threading
import time

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi import Depends, FastAPI, HTTPException, Request          # noqa: E402
from fastapi.testclient import TestClient                             # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "gateway", "vgw"))
pytest.importorskip("m17link_vgw")

from m17link_updater import service, spool                            # noqa: E402
from world import World                                               # noqa: E402
from m17link_vgw.api.routers.update import build_router               # noqa: E402
from m17link_vgw.update import NotInstalled                           # noqa: E402


def viewer(request: Request):
    role = request.headers.get("x-test-role")
    if not role:
        raise HTTPException(401, {"error": "unauthorized"})
    return {"name": "t", "role": role}


def admin(u=Depends(viewer)):
    if u["role"] != "admin":
        raise HTTPException(403, {"error": "forbidden"})
    return u


ADMIN, VIEW = {"x-test-role": "admin"}, {"x-test-role": "viewer"}


def web(client, log=None):
    app = FastAPI()
    app.include_router(build_router(viewer, admin, log, client))
    return TestClient(app)


def test_not_installed():
    def missing():
        raise NotInstalled("no package")
    c = web(missing)
    assert c.get("/api/v1/update/status", headers=VIEW).json() == {"installed": False, "online": False}
    r = c.post("/api/v1/update/jobs", json={"kind": "identify", "device_id": "x"}, headers=ADMIN)
    assert r.status_code == 503


def test_service_not_running(tmp_path):
    c = web(lambda: spool.Client(str(tmp_path)))
    assert c.get("/api/v1/update/status", headers=VIEW).json()["online"] is False
    r = c.post("/api/v1/update/jobs", json={"kind": "identify", "device_id": "x"}, headers=ADMIN)
    assert r.status_code == 503 and not os.path.exists(tmp_path / "requests")


def test_roles_and_shapes(tmp_path):
    c = web(lambda: spool.Client(str(tmp_path)))
    body = {"kind": "identify", "device_id": "x"}
    assert c.post("/api/v1/update/jobs", json=body).status_code == 401
    assert c.post("/api/v1/update/jobs", json=body, headers=VIEW).status_code == 403
    for bad in ({**body, "kind": "restore_stock"}, {**body, "port": "/dev/sda"}, {**body, "device_id": "../x"},
                {**body, "sha256": "zz"}):
        assert c.post("/api/v1/update/jobs", json=bad, headers=ADMIN).status_code == 422, bad


def test_update_through_the_web(tmp_path, rf_root):
    w = World(tmp_path, rf_root, authorize=False)
    ctl = service.Controller(str(w.data), tool=w.tool, port="COM4", only_label="B", port_factory=w.radio.port,
                             leases=w.leases, post_check=w.answer, restart_wait_s=20, power_wait_s=10)
    sha, device_id = w.sha2, w.record["device_id"]
    server = spool.Server(str(tmp_path / "spool"), ctl)
    stop = threading.Event()

    def serve():
        while not stop.is_set():
            server.step()
            time.sleep(0.02)
    t = threading.Thread(target=serve)
    t.start()
    logged = []
    try:
        c = web(lambda: spool.Client(str(tmp_path / "spool")), lambda *a: logged.append(a))
        for _ in range(100):
            s = c.get("/api/v1/update/status", headers=VIEW).json()
            if s["online"]:
                break
            time.sleep(0.02)
        assert s["installed"] and [d["label"] for d in s["devices"]] == ["B"]
        start = {"kind": "update", "device_id": device_id, "sha256": sha, "confirm": sha[-8:]}
        r = c.post("/api/v1/update/authorize", json={"device_id": device_id, "sha256": sha, "confirm": "0" * 8}, headers=ADMIN)
        assert r.status_code == 409 and r.json()["detail"]["error"] == "confirmation_mismatch"
        assert c.post("/api/v1/update/authorize", json={"device_id": device_id, "sha256": sha, "confirm": sha[-8:]},
                      headers=ADMIN).status_code == 200
        assert c.post("/api/v1/update/jobs", json=start, headers=ADMIN).json()["job_id"]
        end = time.monotonic() + 30
        while time.monotonic() < end:
            job = c.get("/api/v1/update/status", headers=VIEW).json()["job"]
            if job and job["state"] == "DONE":
                break
            if job and job["waiting_off"]:
                c.post(f"/api/v1/update/jobs/{job['job_id']}/radio-off", json={"ok": True}, headers=ADMIN)
            if job and job["waiting_restart"]:
                c.post(f"/api/v1/update/jobs/{job['job_id']}/restarted", json={"ok": True}, headers=ADMIN)
            time.sleep(0.05)
        assert job["state"] == "DONE", job
        assert any("approved" in a[1] for a in logged) and any("asked for update" in a[1] for a in logged)
    finally:
        stop.set()
        t.join()


def test_the_web_api_takes_the_saved_program_by_its_name_and_nothing_else_by_a_name():
    """S8-60: the page asks for the unknown program that was kept."""
    from pydantic import ValidationError

    from m17link_vgw.api.routers.update import Start
    assert Start(kind="recover", device_id="d" * 8, sha256="saved", confirm="0" * 8).sha256 == "saved"
    for bad in ("before", "saved ", "x" * 64, "a" * 64 + "saved"):
        with pytest.raises(ValidationError):
            Start(kind="recover", device_id="d" * 8, sha256=bad)
