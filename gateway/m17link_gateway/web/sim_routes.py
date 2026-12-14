# SPDX-License-Identifier: MIT
"""SIMULATION controls: present only when the gateway runs on the simulated network. They play the remote stations,
the gateway radio's operator and the mock Telegram users, for the offline demo and tests. Nothing here exists with a
real radio."""
from __future__ import annotations

from fastapi import Body, Depends
from pydantic import BaseModel, Field


class StationSend(BaseModel):
    text: str = Field(..., min_length=1, max_length=200)
    to: str | None = None
    receipt: bool = True


class TgSay(BaseModel):
    user_id: int
    text: str = Field(..., min_length=1, max_length=4000)
    username: str = Field("", max_length=64)
    reply_to: int | None = None


class Stream(BaseModel):
    src: str
    frames: int = Field(..., ge=0, le=1_000_000)
    frames_bad: int = Field(0, ge=0)
    lich_bad: int = 0
    fn_missing: int = 0
    bits_corrected: int = 0
    rssi_avg_dbm: int | None = -97
    scaled: bool = False


def add_sim_routes(app, gw, operator, ApiError) -> None:
    core = gw.core
    sim = core.sim

    @app.get("/api/v1/sim", tags=["simulation"])
    def sim_state(u: dict = Depends(operator)):
        s = sim.snapshot()
        s["telegram_mock"] = bool(gw.telegram and gw.telegram.simulated)
        if s["telegram_mock"]:
            s["telegram_sent"] = gw.telegram.api.sent[-50:]
        return s

    @app.post("/api/v1/sim/stations/{callsign}/send", tags=["simulation"])
    def station_send(callsign: str, body: StationSend, u: dict = Depends(operator)):
        cs = callsign.upper()
        if cs not in sim.stations:
            raise ApiError(404, "not_found", "no such simulated station")
        with core.lock:
            local = sim.station(cs).send(body.to or core.cfg.gateway.callsign, body.text, receipt=body.receipt)
        return {"local": local, "simulated": True}

    @app.post("/api/v1/sim/operator/{action}", tags=["simulation"])
    def operator_action(action: str, u: dict = Depends(operator)):
        with core.lock:
            if action == "confirm":
                return {"confirmed": sim.confirm_gateway_tx(), "simulated": True}
            if action == "decline":
                sim.decline_gateway_tx()
                return {"declined": True, "simulated": True}
        raise ApiError(404, "not_found", "confirm or decline")

    @app.post("/api/v1/sim/fault/{fault}", tags=["simulation"])
    def fault(fault: str, on: bool = Body(True, embed=True), u: dict = Depends(operator)):
        with core.lock:
            if fault == "unplug":
                sim.unplug_gateway(on)
            elif fault == "restart":
                sim.restart_gateway_radio()
            elif fault == "inhibit":
                sim.set_inhibit(on)
            elif fault == "telegram-outage" and gw.telegram and gw.telegram.simulated:
                gw.telegram.api.outage = on
            else:
                raise ApiError(404, "not_found", "unknown fault")
        core.db.audit(f"api:{u['name']}", "sim.fault", fault, {"on": on})
        return {"fault": fault, "on": on, "simulated": True}

    @app.post("/api/v1/sim/stream", tags=["simulation"])
    def stream(body: Stream, u: dict = Depends(operator)):
        sim.sim_stream(**body.model_dump())
        gw.linkq._next = 0
        return {"simulated": True}

    @app.post("/api/v1/sim/telegram", tags=["simulation"])
    def tg_say(body: TgSay, u: dict = Depends(operator)):
        if not (gw.telegram and gw.telegram.simulated):
            raise ApiError(409, "telegram_mock_off", "the mock Telegram channel is not enabled")
        upd = gw.telegram.api.user_says(body.user_id, body.text, username=body.username, reply_to=body.reply_to)
        return {"update_id": upd["update_id"], "simulated": True}
