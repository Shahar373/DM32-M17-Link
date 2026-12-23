# SPDX-License-Identifier: MIT
"""The five things this link carries, and what this gateway can do with each of them now: receive and transmit, separately, with the reason.

``state``: "ready" (works through a real radio), "simulated", "off" (a setting or a missing program), "no" (nothing here can do it). A page shows
a control as usable only from this table, not from the fact that the control exists."""
from __future__ import annotations


def _s(state: str, why: str = "") -> dict:
    return {"state": state, "why": why}


def _hd(why: str, on: str) -> dict:
    return _s(on) if not why else _s("no" if why in ("firmware_interface", "firmware_no_hd_live", "firmware_rx_only", "codec") else "off", why)


def table(gw) -> list[dict]:
    b, cfg, hd = gw.backend, gw.cfg, gw.hddata
    c = b.capabilities()
    on = "simulated" if c.simulated else "ready"
    mon = getattr(gw, "monitor", None)
    sdr = b if cfg.rx_only else mon.backend if mon else None

    def tx(can: bool) -> dict:
        if c.rx_only:
            return _s("no", "receive_only")
        return (_s(on) if gw.gate.tx_enabled or not b.physical else _s("off", "tx_disabled")) if can else _s("no", "not_in_backend")
    t = hd.tx_state()
    hd_on = hd.session is not None
    hd_sim = "simulated" if hd.simulated else "ready"
    live_sdr = sdr is not None and cfg.radio.rsp1b.hd_live
    from .voice import _imbe_problem
    imbe = _imbe_problem()
    cable = getattr(b, "hd_live_problem", None)
    on_cable = "simulated" if getattr(b, "device_simulated", False) else "ready"
    if cable and not cable("rx"):
        live = _s(on_cable, "codec_missing" if imbe else "")
    elif live_sdr:
        live = _s("simulated" if sdr.capabilities().simulated else "ready", "codec_missing" if imbe else "")       # frames are kept without the codec
    elif sdr is not None:
        live = _s("off", "hd_live_off")
    elif b.kind == "simulator":
        live = _s("simulated", "codec_missing" if imbe else "")
    else:
        live = _hd(cable("rx") if cable else "firmware_interface", on)
    return [
        {"id": "m17_packet", "rx": _s(on) if c.rx_packet else _s("no", "not_in_backend"), "tx": tx(c.tx_packet)},
        {"id": "m17_voice", "rx": _s(on) if c.rx_voice else _s("no", "not_in_backend"), "tx": tx(c.tx_voice)},
        {"id": "data_only", "rx": _s("simulated" if gw.dataonly.info()["can_simulate"] else "no", "no_transport"),
         "tx": _s("simulated" if gw.dataonly.info()["can_simulate"] else "no", "no_transport")},
        {"id": "hd_data", "rx": _s(hd_sim) if hd_on else _s("off", "hddata_off"),
         "tx": _s(hd_sim) if t["possible"] else _s("no" if t["locked"] or t["problem"] == "receive_only" else "off", t["problem"])},
        {"id": "hd_live", "rx": live, "tx": _s("no", "receive_only") if c.rx_only else _hd(
            cable("tx") or ("codec_missing" if imbe else "") or b.hdvoice.state_problem() if cable else "firmware_interface", on_cable)},
    ]
