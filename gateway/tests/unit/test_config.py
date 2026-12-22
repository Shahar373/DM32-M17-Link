# SPDX-License-Identifier: MIT
"""Configuration (m17link_vgw.config): the safe defaults the safety and privacy rules rest on, and validation.

Covers: simulator backend / TX disabled / location sharing off / Telegram mock / loopback by default; live Telegram
needs a token *file*; auth cannot be disabled on a non-loopback address; callsign normalisation and validation;
location.lost_after_s must exceed stale_after_s; the packet text limit; public_dict hides token paths.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from m17link_vgw.config import Config, load, norm_callsign


def test_safe_defaults():
    c = Config()
    assert c.radio.backend == "simulator"
    assert c.simulated and not c.physical
    assert c.radio.tx_enabled is False
    assert c.location.sharing_enabled is False
    assert c.telegram.mode == "mock"
    assert c.telegram.token_file == ""
    assert c.server.host == "127.0.0.1"
    assert c.security.auth_required is True
    assert c.messaging.hold_queued_after_restart is True
    assert c.radio.pluto.tx_freq_correction_hz == 0      # a per-unit measurement is never a default


def test_physical_backends_are_physical():
    for b in ("pluto", "split_sdr", "dm32"):
        c = Config.model_validate({"radio": {"backend": b}})
        assert c.physical and not c.simulated
        assert c.radio.tx_enabled is False


def test_live_telegram_requires_token_file(tmp_path):
    with pytest.raises(ValidationError, match="token_file"):
        Config.model_validate({"telegram": {"mode": "live"}})
    c = Config.model_validate({"telegram": {"mode": "live", "token_file": str(tmp_path / "tok")}})
    assert c.telegram.mode == "live"


def test_auth_cannot_be_disabled_off_loopback():
    with pytest.raises(ValidationError, match="auth_required"):
        Config.model_validate({"server": {"host": "100.64.1.2"}, "security": {"auth_required": False}})
    with pytest.raises(ValidationError):
        Config.model_validate({"server": {"host": "0.0.0.0"}, "security": {"auth_required": False}})
    for h in ("127.0.0.1", "::1", "localhost"):
        assert Config.model_validate({"server": {"host": h}, "security": {"auth_required": False}})
    # auth on: any host is accepted
    assert Config.model_validate({"server": {"host": "100.64.1.2"}}).security.auth_required


def test_callsign_validation_and_normalisation():
    assert norm_callsign(" 4x1abc ") == "4X1ABC"
    assert Config.model_validate({"gateway": {"callsign": "gw1tst"}}).gateway.callsign == "GW1TST"
    for bad in ("", "TOOLONGCALL", "AB CD", "4X1ABC!", "שלום"):
        with pytest.raises(ValueError):
            norm_callsign(bad)
        with pytest.raises(ValidationError):
            Config.model_validate({"gateway": {"callsign": bad}})


def test_lost_after_must_exceed_stale_after():
    with pytest.raises(ValidationError, match="lost_after_s"):
        Config.model_validate({"location": {"stale_after_s": 90, "lost_after_s": 90}})
    with pytest.raises(ValidationError):
        Config.model_validate({"location": {"stale_after_s": 100, "lost_after_s": 50}})
    assert Config.model_validate({"location": {"stale_after_s": 30, "lost_after_s": 31}})


def test_text_limit_fits_one_m17_packet():
    # SMS = type byte + text + NUL in 823 bytes of packet data -> at most 821 bytes of text
    assert Config.model_validate({"messaging": {"max_text_bytes": 821}})
    with pytest.raises(ValidationError):
        Config.model_validate({"messaging": {"max_text_bytes": 822}})


def test_unknown_keys_refused():
    with pytest.raises(ValidationError):
        Config.model_validate({"radio": {"tx_enable": True}})        # a typo must not silently do nothing


def test_tx_attenuation_bounds():
    with pytest.raises(ValidationError):
        Config.model_validate({"radio": {"pluto": {"tx_attenuation_db": 5}}})
    with pytest.raises(ValidationError):
        Config.model_validate({"radio": {"pluto": {"tx_attenuation_db": -90}}})


def test_public_dict_hides_token_paths(tmp_path):
    c = Config.model_validate({"telegram": {"mode": "live", "token_file": "/etc/secret/tg_token"},
                               "security": {"token_file": "/etc/secret/tokens.json"}})
    d = c.public_dict()
    assert d["telegram"]["token_file"] is True and d["security"]["token_file"] is True
    assert "/etc/secret" not in repr(d)


def test_load_merges_overrides_and_absolutises_data_dir(example_toml, tmp_path):
    c = load(example_toml, {"gateway": {"data_dir": "rel-dir"}, "radio": {"can": 3}})
    assert c.gateway.callsign == "N0CALL"
    assert c.radio.can == 3 and c.radio.tx_enabled is False
    assert c.gateway.data_dir.startswith("/") and c.gateway.data_dir.endswith("rel-dir")


@pytest.mark.parametrize("url", [
    "http://tiles.example.org/{z}/{x}/{y}.png", "https://tiles.example.org/{z}/{x}.png",
    "https://*.example.org/{z}/{x}/{y}.png", "https://{s}.example.org/{z}/{x}/{y}.png",
    "https://a.example.org; script-src *//{z}/{x}/{y}.png", "https://a.example.org 'unsafe-inline'/{z}/{x}/{y}.png",
    "https://user:pw@example.org/{z}/{x}/{y}.png", "https://localhost/{z}/{x}/{y}.png",
    "https://192.168.1.5/{z}/{x}/{y}.png", "https://a.example.org/{z}/{x}/{y}.png\n"])
def test_online_map_urls_that_could_widen_the_policy_are_refused(url):
    from m17link_vgw.config import Config
    src = {"id": "x", "name": "X", "attribution": "(c) X", "url": url}
    with pytest.raises(ValueError):
        Config.model_validate({"maps": {"online": True, "online_sources": [src]}})
    ok = src | {"url": "https://tiles.example.org/{z}/{x}/{y}.png"}
    assert Config.model_validate({"maps": {"online_sources": [ok]}}).maps.offered() == []
    with pytest.raises(ValueError):          # attribution is not optional, and ids are unique
        Config.model_validate({"maps": {"online_sources": [ok | {"attribution": ""}]}})
    with pytest.raises(ValueError):
        Config.model_validate({"maps": {"online_sources": [ok, ok]}})
